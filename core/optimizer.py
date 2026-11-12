import os
import re
import subprocess
import psutil

def set_ultimate_power_plan(enable: bool = True):
    """Keep the existing power-plan strategy, reporting success only after readback."""
    guid_pattern = r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"

    def run(*args):
        return subprocess.run(["powercfg", *args], capture_output=True, text=True, timeout=15,
                              creationflags=subprocess.CREATE_NO_WINDOW)

    def activate(guid, message):
        result = run("/setactive", guid)
        if result.returncode != 0:
            return False, "PowerCfg activation failed: " + (result.stderr or result.stdout or str(result.returncode)).strip()
        active = run("/getactivescheme")
        found = re.search(guid_pattern, active.stdout, re.IGNORECASE)
        if active.returncode != 0 or found is None or found[0].lower() != guid.lower():
            return False, "PowerCfg activation could not be verified."
        return True, message

    try:
        if not enable:
            return activate("381b4222-f694-41f0-9685-ff5bb560df2e", "Reverted to Balanced Power Plan.")
        plans = run("/list")
        if plans.returncode != 0:
            return False, "PowerCfg list failed: " + (plans.stderr or plans.stdout or str(plans.returncode)).strip()
        match = re.search(r"Power Scheme GUID:\s+(" + guid_pattern + r")\s+\(Ultimate Performance\)", plans.stdout, re.IGNORECASE)
        if match:
            return activate(match[1], "Ultimate Performance activated (Existing scheme).")
        duplicate = run("-duplicatescheme", "e9a42b02-d5df-448d-aa00-03f14749eb61")
        created = re.search(guid_pattern, duplicate.stdout, re.IGNORECASE)
        if duplicate.returncode == 0 and created:
            return activate(created[0], "Ultimate Performance unlocked & engaged.")
        return activate("8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "Fallback to High Performance plan.")
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"PowerCfg error: {exc}"

def apply_process_tuning(set_high_prio: bool = True, skip_core_0: bool = True):
    """Can thiệp CPU Priority và Affinity cho VALORANT-Win64-Shipping.exe."""
    target_pid = None
    for proc in psutil.process_iter(['name', 'pid']):
        try:
            if proc.info['name'] and proc.info['name'].lower() == "valorant-win64-shipping.exe":
                target_pid = proc.info['pid']
                break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not target_pid:
        return False, "Target process 'VALORANT-Win64-Shipping.exe' is not running."

    try:
        p = psutil.Process(target_pid)
        ops = []

        if set_high_prio:
            p.nice(psutil.HIGH_PRIORITY_CLASS)
            ops.append("Priority: HIGH")
        else:
            p.nice(psutil.NORMAL_PRIORITY_CLASS)
            ops.append("Priority: NORMAL")

        total_cores = os.cpu_count() or 4
        if skip_core_0 and total_cores > 1:
            p.cpu_affinity(list(range(1, total_cores)))
            ops.append(f"Affinity: Cores 1..{total_cores-1} (Core 0 isolated)")
        else:
            p.cpu_affinity(list(range(total_cores)))
            ops.append("Affinity: ALL CORES")

        return True, " | ".join(ops)
    except psutil.AccessDenied:
        return False, "Access Denied by Vanguard. Run SR_DRIVER as Administrator."
    except Exception as e:
        return False, f"Process tuning exception: {str(e)}"