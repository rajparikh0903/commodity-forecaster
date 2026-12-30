"""Limits, repeated answers, and telling visitors apart. All of it lives in memory only.

Everything starts again when Render's free server sleeps. That is safe: Groq's own limit
cannot be reset, and going past it costs nothing.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import OrderedDict, defaultdict, deque

SITE_AI_PER_DAY = 70             # Groq allows about 90. The rest covers retries and the weekly check.
SITE_AI_PER_MINUTE = 3
VISITOR_PER_MINUTE = 5
VISITOR_AI_PER_DAY = 15
KEPT_ANSWERS = 500
MOST_VISITORS = 5000

SECRET = secrets.token_bytes(32)     # new at every start, so a scrambled code means nothing elsewhere


def scramble(*parts):
    return hmac.new(SECRET, "\x1f".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()


def visitor(request):
    """A scrambled code for the visitor's address, or None when it cannot be told.

    Render stands between visitors and the API. VISITOR_HEADER names the header in which it
    passes the address on. Without that setting the direct address is used, as on a PC.
    """
    header = os.getenv("VISITOR_HEADER", "").strip()
    address = request.headers.get(header, "").strip() if header else request.client and request.client.host
    return scramble("visitor", address) if address else None


class Limits:
    def __init__(self, clock=time.time):
        self.clock, self.lock = clock, threading.Lock()
        self.reset()

    def reset(self):
        self.day, self.ai_today, self.visitor_ai_today = None, 0, defaultdict(int)
        self.ai_times, self.visitor_times = deque(), OrderedDict()
        self.paused_until = 0
        self.answers = OrderedDict()

    @staticmethod
    def recent(times, now):
        while times and times[0] <= now - 60:
            times.popleft()
        return len(times)

    def too_many(self, who):
        """Counts one question, and says whether this visitor has asked too many this minute."""
        if who is None:
            return False
        with self.lock:
            now = self.clock()
            times = self.visitor_times.setdefault(who, deque())
            self.visitor_times.move_to_end(who)
            while len(self.visitor_times) > MOST_VISITORS:
                self.visitor_times.popitem(last=False)
            if self.recent(times, now) >= VISITOR_PER_MINUTE:
                return True
            times.append(now)
            return False

    def refuse_ai(self, who):
        """None, and the question is counted, or why the AI cannot be used: 'busy', 'resting' or 'unavailable'."""
        with self.lock:
            now = self.clock()
            today = int(now // 86400)
            if today != self.day:
                self.day, self.ai_today, self.visitor_ai_today = today, 0, defaultdict(int)
            if now < self.paused_until:
                return "resting" if self.paused_until - now > 3600 else "unavailable"
            if self.ai_today >= SITE_AI_PER_DAY or who and self.visitor_ai_today[who] >= VISITOR_AI_PER_DAY:
                return "resting"
            if self.recent(self.ai_times, now) >= SITE_AI_PER_MINUTE:
                return "busy"
            self.ai_times.append(now)
            self.ai_today += 1
            if who:
                self.visitor_ai_today[who] += 1
            return None

    def pause(self, seconds):
        """Leave the AI alone for a while after it refused."""
        with self.lock:
            self.paused_until = max(self.paused_until, self.clock() + seconds)

    def remembered(self, code, version):
        """An earlier answer to the same question, unless the data has changed since."""
        with self.lock:
            saved = self.answers.get(code)
            return saved[1] if saved and saved[0] == version else None

    def remember(self, code, version, answer):
        with self.lock:
            self.answers[code] = (version, answer)
            while len(self.answers) > KEPT_ANSWERS:
                self.answers.popitem(last=False)


limits = Limits()
