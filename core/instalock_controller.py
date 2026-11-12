import time

from core.instalock import AGENTS, InstalockEngine


class InstalockController:
    """One session shared by the dock and the interactive picker."""
    def __init__(self, saved_cfg, save_config):
        self.engine = InstalockEngine()
        self.save_config = save_config
        agent = saved_cfg.get("instalock_agent_id")
        self.selected_agent_id = agent if agent in AGENTS.values() else None
        delay = saved_cfg.get("instalock_delay_seconds", 5)
        self.delay_seconds = delay if type(delay) is int and 0 <= delay <= 60 else 5
        self.overlay_hotkey = saved_cfg.get("instalock_overlay_hotkey", "ctrl+shift+i")
        if not isinstance(self.overlay_hotkey, str) or not self.overlay_hotkey.strip():
            self.overlay_hotkey = "ctrl+shift+i"
        self.change_hotkey = None
        self.revision = 0

    def select_agent(self, name):
        if self.engine.running:
            return
        self.selected_agent_id = AGENTS[name]
        self.revision += 1
        self.save_config("instalock_agent_id", self.selected_agent_id)

    def set_delay(self, value):
        if self.engine.running:
            return self.delay_seconds
        try:
            delay = int(str(value).strip())
            if not 0 <= delay <= 60:
                raise ValueError()
        except ValueError:
            raise ValueError("Thời gian chờ phải là số nguyên từ 0 đến 60 giây.") from None
        self.delay_seconds = delay
        self.revision += 1
        self.save_config("instalock_delay_seconds", delay)
        return delay

    def toggle(self):
        if self.engine.running:
            self.engine.stop()
        else:
            self.engine.start(self.selected_agent_id, self.delay_seconds)

    def overlay_payload(self):
        if self.engine.overlay is not None:
            return self.engine.overlay
        receipt = self.engine.verified_lock
        if receipt is not None and time.monotonic() < receipt[1]:
            return receipt[0], "LOCK VERIFIED"
        return None
