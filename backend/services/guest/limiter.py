import asyncio
from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo('Asia/Shanghai')


class GuestLimiter:
    def __init__(self, limit, ip_limit):
        self.limit = limit
        self.ip_limit = ip_limit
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
        reset = datetime.combine(day + timedelta(days=1), time.min, SHANGHAI)
        remaining = min(self.limit - self.devices[guest], self.ip_limit - self.ips[ip])
        return dict(limit=self.limit, used=self.devices[guest], remaining=max(0, remaining),
                    reset_at=reset.isoformat())

    async def quota(self, guest, ip):
        async with self.lock:
            return self._quota(guest, ip)

    async def reserve(self, guest, ip):
        """Hold the device while checking the index, without charging it."""
        async with self.lock:
            if guest in self.active:
                return 'guest_stream_busy', None
            quota = self._quota(guest, ip)
            if not quota['remaining']:
                return 'guest_quota_exceeded', quota
            self.active.add(guest)
            return None, quota

    async def charge(self, guest, ip):
        async with self.lock:
            # Other devices may have used the last IP slot during preflight.
            quota = self._quota(guest, ip)
            if not quota['remaining']:
                return False, quota
            self.devices[guest] += 1
            self.ips[ip] += 1
            return True, self._quota(guest, ip)

    async def release(self, guest):
        async with self.lock:
            self.active.discard(guest)
