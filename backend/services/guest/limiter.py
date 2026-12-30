import asyncio
from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo('Asia/Shanghai')


class GuestLimiter:
    def __init__(self, limit, ip_limit, vision_limit=3, vision_ip_limit=15):
        self.limit = limit
        self.ip_limit = ip_limit
        self.vision_limit = vision_limit
        self.vision_ip_limit = vision_ip_limit
        self.vision_devices = Counter()
        self.vision_ips = Counter()
        self.charged = {}
        self.lock = asyncio.Lock()
        self.active = set()
        self.day = None
        self.devices = Counter()
        self.ips = Counter()

    def _quota(self, guest, ip):
        day = datetime.now(SHANGHAI).date()
        if day != self.day:
            self.day = day
            self.devices.clear()
            self.ips.clear()
            self.vision_devices.clear()
            self.vision_ips.clear()
            self.charged.clear()
        reset = datetime.combine(day + timedelta(days=1), time.min, SHANGHAI)
        remaining = min(self.limit - self.devices[guest], self.ip_limit - self.ips[ip])
        vision_left = min(remaining, self.vision_limit - self.vision_devices[guest],
                          self.vision_ip_limit - self.vision_ips[ip])
        return dict(vision_limit=self.vision_limit, vision_remaining=max(0, vision_left),
                    limit=self.limit, used=self.devices[guest], remaining=max(0, remaining),
                    reset_at=reset.isoformat())

    async def quota(self, guest, ip):
        async with self.lock:
            return self._quota(guest, ip)

    async def reserve(self, guest, ip, vision=False):
        """Hold the device while checking the index, without charging it."""
        async with self.lock:
            if guest in self.active:
                return 'guest_stream_busy', None
            quota = self._quota(guest, ip)
            if not quota['remaining']:
                return 'guest_quota_exceeded', quota
            if vision and not quota['vision_remaining']:
                return 'guest_vision_quota_exceeded', quota
            self.active.add(guest)
            return None, quota

    async def charge(self, guest, ip, vision=False):
        async with self.lock:
            # Other devices may have used the last IP slot during preflight.
            quota = self._quota(guest, ip)
            if not quota['remaining'] or (vision and not quota['vision_remaining']):
                return False, quota
            self.charged[guest] = (ip, vision)
            if vision:
                self.vision_devices[guest] += 1
                self.vision_ips[ip] += 1
            self.devices[guest] += 1
            self.ips[ip] += 1
            return True, self._quota(guest, ip)

    async def refund(self, guest, ip, vision=False):
        async with self.lock:
            self._quota(guest, ip)  # A pre-midnight charge must not refund a new day.
            if self.charged.get(guest) == (ip, vision):
                del self.charged[guest]
                self.devices[guest] -= 1
                self.ips[ip] -= 1
                if vision:
                    self.vision_devices[guest] -= 1
                    self.vision_ips[ip] -= 1

    async def release(self, guest):
        async with self.lock:
            self.charged.pop(guest, None)
            self.active.discard(guest)
