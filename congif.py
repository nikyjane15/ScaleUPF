app_ip = "10.146.100.31"  #ip del pktgen
queue = False

waiting_scale = 2

ip_ueransim = "10.250.0.23"
ip_scaler = "192.168.131.239"
passw_scaler = "ubuntu"

ip_pod = "192.168.131.210"
pss_pod = "ubuntu"

channel = ['os-8:instance-000000f2', 'os-8:instance-000000f6']

# dichiara le stringhe del NFVCL da usare
blue_id= "2Z3JV2"
nfvcl_base_url = "http://192.168.131.146:5002"  # URL del NFVCL
nfvcl_release_rest = "/nfvcl/v2/api/blue/sdcore_upf/green_queue_release_ip"  # svuota la coda quando il pod è su
nfvcl_add_rest = "/nfvcl/v2/api/blue/sdcore_upf/green_queue_add_ip"  # aggiunge una nuova coda con l'ip
nfvcl_setup_rest = "/nfvcl/v2/api/blue/sdcore_upf/green_queue_setup"  # crea la coda
nfvcl_remove_rest = "/nfvcl/v2/api/blue/sdcore_upf/green_queue_remove"  # elimina la coda

#timeout di quando devi dare il segnale di scalare a 0
timeout = 5 # in secs
managed_hosts = {"10.146.100.31.UDP.8080": None}

