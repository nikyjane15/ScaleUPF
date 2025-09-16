#!/bin/python
import sys
#use congif to set timeout to scale to 0, and if you want UPF with queue or not
#

import kubernetes
import json
import requests
import redis
import openpyxl

import pyshark
import time

import threading
import asyncio
import signal


import congif
import socket
import physical_routerBESS
from fabric import Connection
import paramiko
from datetime import datetime

import os
import select

print(os.getcwd())
local_interface = 'ens7'
timeout = congif.timeout  # in secs
managed_hosts = congif.managed_hosts
lock = threading.Lock()
capture = None
event = threading.Event()
data = []

terminating_flag = None
count=0
# to start scaling
ip_client = congif.ip_scaler
pss = congif.passw_scaler
c = Connection(host="ubuntu@" + ip_client, connect_kwargs={"password": pss})
stop_event = threading.Event()

channels = congif.channel

# to start data collection on Pod server
ip_pod = congif.ip_pod
pss_pod = congif.pss_pod
c1 = Connection(host="ubuntu@" + ip_pod, connect_kwargs={"password": pss_pod})

server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
server_socket.bind(('0.0.0.0', 6002))
server_socket.setblocking(False)

kubernetes.config.load_kube_config()
wait = congif.waiting_scale
api_client = kubernetes.client.AppsV1Api()

if not congif.queue:
    with open('no_queue_setup.json') as file:
        obj = json.load(file)
        print("UPF no queue")

else:
    with open('queue_setup.json') as file:
        obj = json.load(file)
        print("queue UPF")


# using api, asks the NFVCL to create add a new queue
requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_setup_rest}?blue_id={congif.blue_id}", json=obj)

"""
# Add IP alla coda
for full_key in managed_hosts.keys():
    ip_address = ".".join(full_key.split(".")[:4])
    print("creation queue UPF for: " + ip_address)
    requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_add_rest}?blue_id={congif.blue_id}",
                 json={"dnn": "internet", "ip": ip_address})
"""



#Packet transmitter with client queue handling
def run_bess_physical():
    physical_routerBESS.main(stop_event)
def run_scale_up_down_queue():
    global terminating_flag
    print("[ScalerUE Queue] Started.")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(ip_client, username="ubuntu", password=pss)

    transport = client.get_transport()
    channel = transport.open_session()
    channel.exec_command(f"cd /home/ubuntu/pktgen-queue && sudo ./nr-binder {congif.ip_ueransim} ./target/release"
                         f"/client client.yaml")
    buffer = ""
    exit_status = None

    while True:
        if channel.recv_ready():
            data = channel.recv(1024).decode("utf-8", errors="ignore")
            buffer += data

            # processa riga per riga
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                print(line)

                if "terminating receiving thread" in line:
                    terminating_flag = True

        if channel.exit_status_ready():
            exit_status = channel.recv_exit_status()
            break

        time.sleep(0.1)

    client.close()

    if exit_status == 0:
        stop_event.set()
        print("[ScalerUE Queue] Finished Packets")


#runs collector of metrics on pod
def run_metric_collector():
    print("[CPU, Memory, Disk] Started.")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(ip_pod, username="ubuntu", password=pss_pod)

    transport = client.get_transport()
    transport.set_keepalive(30)  # evita chiusura su debug
    channel = transport.open_session()
    channel.get_pty()
    channel.exec_command("cd /home/ubuntu/Physicals && /home/ubuntu/.local/bin/poetry run python -m main")

    try:
        while not channel.exit_status_ready():
            if stop_event.is_set():
                print("[Metric] Stop event attivo → invio Ctrl+C...")
                channel.send("\x03")  # Simula Ctrl+C (SIGINT remoto)
                break

            # Legge eventuale output
            while channel.recv_ready():
                output = channel.recv(1024).decode(errors="ignore")
                # print(output, end="")

            while channel.recv_stderr_ready():
                error = channel.recv_stderr(1024).decode(errors="ignore")
                # print(error, end="")

            time.sleep(0.2)

        result = channel.recv_exit_status()
        print(f"[Metric] Comando terminato con exit code {result}")

    finally:
        channel.close()
        client.close()

#gets energy from UPF and Pod
def redis_energy():
    print("")
    # Connect to local Redis instance
    r = redis.Redis(
        host='redis.maas',
        port=6379,
        decode_responses=True  # <-- this will ensure that binary data is decoded
    )

    pubsub = r.pubsub()
    pubsub.subscribe(channels)
    print(f"Subscribed to {channels}. Waiting for messages...")
    for message in pubsub.listen():
        if stop_event.is_set():
            break
        data.append(message)
    print("[Redis] Stop event received. Exiting.")


# Funzione per aggiungere worksheet con i dati filtrati
def add_vm_sheet(wb, vm_name, data):
    ws = wb.create_sheet(title=vm_name)
    ws.append(["timestamp", "time", "energy_j"])  # intestazioni
    for row in data:
        time_str = datetime.fromtimestamp(row["timestamp"]).strftime("%H:%M:%S")
        ws.append([row["timestamp"]*1000000000, time_str, row["energy_j"]])


#saves csv of energies collected during test
def redis_csv():
    parsed_data = []
    for entry in data:
        if entry['type'] == 'message':
            try:
                data_dict = json.loads(entry['data'])  # parsing JSON
                # conversione da microjoule a joule
                if "energy_uj" in data_dict:
                    data_dict["energy_j"] = data_dict["energy_uj"] / 1_000_000
                    del data_dict["energy_uj"]  # rimuovi il campo vecchio se non serve
                parsed_data.append(data_dict)
            except json.JSONDecodeError:
                print(f"Errore nel parsing di: {entry['data']}")

    # Creazione Excel
    wb = openpyxl.Workbook()

    # Rimuovo il foglio vuoto creato di default
    default_sheet = wb.active
    wb.remove(default_sheet)

    # Filtraggio dati
    data_f2 = [d for d in parsed_data if d["vm_name"] == "instance-000000f2"]
    data_f6 = [d for d in parsed_data if d["vm_name"] == "instance-000000f6"]

    # Aggiungo i due worksheet
    add_vm_sheet(wb, "UPF Energy", data_f2)
    add_vm_sheet(wb, "VM Application Energy", data_f6)

    # Salvataggio file
    wb.save("energia.xlsx")
    print("Dati salvati in energia.xlsx con due worksheet")


# Sniffs tranport layer packets
def packet_sniffer():
    global capture
    print("[Sniffer] Started.")
    capture = pyshark.LiveCapture(interface=local_interface)
    asyncio.set_event_loop(asyncio.new_event_loop())
    loop = asyncio.get_event_loop()
    try:
        for packet in capture.sniff_continuously(packet_count=None):
            if stop_event.is_set():
                break
            if not packet.transport_layer:
                continue
            key = packet['ip'].dst + "." + packet.transport_layer + "." + packet[packet.transport_layer].dstport
            if key in managed_hosts:
                #print(f"[Packet] Received: {key} at {packet.sniff_time}")
                with lock:
                    managed_hosts[key] = packet.sniff_time
    except Exception as e:
        print(f"[Sniffer] Error: {e}")
    finally:
        print("[Sniffer] Stopping capture.")
        capture.close()
        print("[Sniffer] Stopped.")

# Scale up function
def scaleup_agent():
    # receives message from socket
    global count
    while not stop_event.is_set():
        ready = select.select([server_socket], [], [], 1.0)
        if ready[0]:
            try:

                message, address = server_socket.recvfrom(4)

                #print(socket.inet_ntoa(message))
                # scales the application in the worker to 1
                api_response = api_client.patch_namespaced_deployment_scale("pktgen-server", "pktgen",
                                                                            {'spec': {'replicas': 1}})
                time.sleep(wait)
                # ask the nfvcl to release the packets in the queue
                # ---> da vedere xke se aspetti fa sequence error e non risponde ai pacchetti--- time.sleep(5) RISOLTO
                b = requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_release_rest}?blue_id=2Z3JV2",
                                 json={"dnn": "internet", "ip": congif.app_ip})
                print("[ScaleUE] Scaled to 1")
                print("[NFVCL] Queue released")
            except Exception as e:
                print(f"[ScaleupThread] Error receiving data: {e}")
    print("[ScaleupThread] Stop event received. Exiting.")

# Scale down function
def timeout_worker():
    global terminating_flag
    while 1:
        if stop_event.is_set():
            print("[Timeout_worker] Stop Scale Zero")
            break
        now = datetime.now()
        lock.acquire()
        for host in managed_hosts.keys():
            if managed_hosts[host]:
                duration = now - managed_hosts[host]
                if terminating_flag:
                    break
                if duration.total_seconds() > timeout:
                    print(f"[TIMEOUT] No traffic for {timeout} seconds on {host}. Scaling down.")
                    managed_hosts[host] = None
                    ip_addres = ".".join(host.split(".")[:4])
                    api_client.patch_namespaced_deployment_scale(
                        "pktgen-server", "pktgen", {'spec': {'replicas': 0}})
                    print(f"[K8s] App scaled to zero: {host}")

                    a = requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_add_rest}?blue_id=2Z3JV2",
                                     json={"dnn": "internet", "ip": ip_addres})
        lock.release()
        time.sleep(1)


def main():
    threads = []
    scaleup_thread = threading.Thread(target=scaleup_agent, name="ScaleupThread")
    worker_thread = threading.Thread(target=timeout_worker, name="TimeoutThread")
    redis_thread = threading.Thread(target=redis_energy, name="Redis")
    ue_scaler = threading.Thread(target=run_scale_up_down_queue, name="ScalerUE Queue")
    metric_collector = threading.Thread(target=run_metric_collector, name="Metrics")
    sniffer_thread = threading.Thread(target=packet_sniffer, name="Sniffer")
    bess_phy_thread = threading.Thread(target=run_bess_physical, name="Bess_phy")

    threads.extend([scaleup_thread, worker_thread, redis_thread, ue_scaler, metric_collector,bess_phy_thread])

    sniffer_thread.start()
    time.sleep(3)

    for t in threads:
        t.start()

    try:
        while True:
            if stop_event.is_set():
                print("[Main] stop_event attivo")
                os.kill(os.getpid(), signal.SIGINT)  # come se avessi premuto Ctrl+C
            time.sleep(0.5)

    except KeyboardInterrupt:
        print("KeyboardInterrupt received. Stopping all threads...")
        stop_event.set()
        #a = requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_remove_rest}?blue_id=2Z3JV2", json={"dnn": "internet"})
        redis_csv()
        print("Interrupted by user")

    finally:
        print("Cleaning up resources...")
        a = requests.put(f"{congif.nfvcl_base_url}{congif.nfvcl_remove_rest}?blue_id=2Z3JV2", json={"dnn": "internet"})
        server_socket.close()
        sniffer_thread.join()
        for t in threads:
            t.join()
            time.sleep(0.2)
        if not congif.queue:
            print("UPF no queue")

        else:
            print("queue UPF")

        print("All threads stopped. Energies Saved.")


if __name__ == "__main__":
    main()
