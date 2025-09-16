import psutil
import time
import datetime
import pandas as pd
from openpyxl.workbook import Workbook

# Parametri
INTERVAL = 1.5  # secondi tra una misurazione e l'altra
DURATION = 10  # durata totale del test in secondi
OUTPUT_FILE = "system_performance_routerBESS.xlsx"


def get_system_stats():
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cpu = psutil.cpu_percent(interval=1, percpu=True)
    cpu_times = psutil.cpu_times()
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage('/')
    return {
        "Timestamp": ts,
        "CPU%": cpu,
        "Memory (%)": mem.percent,
        "Mem Total (GB)": round(mem.total / (1024 ** 3), 2),
        "Mem Used (GB)": round(mem.used / (1024 ** 3), 2),
        "Disk (%)": disk.percent,
        "CPU User Time(s)": round(cpu_times.user, 2),
        "CPU System Time(s)": round(cpu_times.system, 2),
        "CPU Idle Time(s)": round(cpu_times.idle, 2),
        "Softirq": round(cpu_times.softirq, 2),
        "Irq": round(cpu_times.irq, 2)
    }
"""
    for i, data in enumerate(cpu):
        stats[f"CPU {i} %"] = data

    return stats
"""

def main(stop_event):
    # Lista in RAM
    data = []
    print("[BESS] Started BESS phy collector")
    while not stop_event.is_set():
        stats = get_system_stats()
        data.append(stats)
        time.sleep(INTERVAL)

    df = pd.DataFrame(data)
    df.to_excel(OUTPUT_FILE, index=False)
    print(f"\n[BESS] Test completato, dati salvati in '{OUTPUT_FILE}'")


if __name__ == "__main__":
    main()
