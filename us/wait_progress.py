"""Display measured worker progress in the spare space in the hunt footer."""
import math
import re
import time
import tkinter as tk
from tkinter import ttk, font as tkfont
from collections import deque


STAGES = {"等待": "wait", "Waiting": "wait", "录制": "record", "Recording": "record",
          "进度": "search", "Progress": "search"}
PAIR = re.compile(r"(\d[\d,]*)\s*/\s*(\d[\d,]*)\s*(?:帧|frames?\b)")


def read_frames(line, target=None):
    """PRESSAT includes the safety margin in its limit, not in the chosen wait."""
    tag, _, text = line.partition("]")
    stage = STAGES.get(tag[1:])
    pair = PAIR.search(text) if stage else None
    if not pair:
        return None
    done, total = (int(x.replace(",", "")) for x in pair.groups())
    if not total:
        return None
    if stage == "wait" and target and ("等待上限" in text or "wait limit" in text):
        total = target
    return stage, min(done, total), total


class Pace:
    """Reset on new stages, rewinds and pauses. Never count time as frames."""
    def __init__(self):
        self.key = None
        self.points = deque(maxlen=128)

    def eta(self, stage, current, total, now):
        key = stage, total
        pts = self.points
        if self.key != key or (pts and (current < pts[-1][1] or now - pts[-1][0] > 10)):
            pts.clear()
        self.key = key
        if not pts or current != pts[-1][1]:
            pts.append((now, current))
        while len(pts) > 2 and now - pts[1][0] >= 12:
            pts.popleft()
        elapsed = pts[-1][0] - pts[0][0]
        delta = current - pts[0][1]
        if elapsed < 2 or delta <= 0 or current >= total:
            return ""
        seconds = math.ceil((total-current)*elapsed/delta)
        hours, rest = divmod(seconds, 3600)
        return ("%d:" % hours if hours else "") + "%02d:%02d" % divmod(rest, 60)


class WaitProgress:
    def __init__(self, status, translate, font, blue, navy, muted, background, track):
        self.status, self.L = status, translate
        self.layout = dict(side="left", fill="x", expand=True, padx=(6, 14))
        self.status.config(anchor="w")
        self.status.pack(**self.layout)
        self.box = tk.Frame(status.master, bg=background)
        self.box.columnconfigure(1, weight=1)
        # Button space is reserved before this frame is packed.
        def label(col, color, bold=False):
            item = tk.Label(self.box, bg=background, fg=color, anchor="w", bd=0, pady=0,
                            font=(font, 10, "bold" if bold else "normal"))
            item.grid(row=0, column=col, sticky="w", padx=(0, 10 if col < 3 else 0))
            return item
        self.caption = label(0, blue, True)
        self.frames = label(1, navy)
        self.hint = label(2, muted)
        self.remaining = label(3, navy)
        style = "Wait.Horizontal.TProgressbar"
        ttk.Style(status).configure(style, thickness=8, background=blue, troughcolor=track,
                                    bordercolor=track, lightcolor=blue, darkcolor=blue)
        self.bar = ttk.Progressbar(self.box, length=20, mode="determinate", style=style)
        self.bar.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        self.box.bind("<Configure>", self._fit)
        self.text_font = tkfont.Font(root=status, font=self.frames.cget("font"))
        self.title_font = tkfont.Font(root=status, font=self.caption.cget("font"))
        self.labels = None
        self.active = False
        self.target = None
        self.pace = Pace()
        self.eta_text = ""

    def _fit(self, event=None):
        width = self.box.winfo_width()
        if not self.labels:
            return
        title, pct, frames, compact = self.labels
        caption = title + "  " + pct
        # The first layout may be hidden, so get actual widths on Configure.
        if width > 1 and self.title_font.measure(caption) + self.text_font.measure(frames) + 26 > width:
            frames = compact
            if self.title_font.measure(caption) + self.text_font.measure(frames) + 26 > width:
                caption = pct
        self.caption.config(text=caption)
        self.frames.config(text=frames)
        required = self.caption.winfo_reqwidth() + self.frames.winfo_reqwidth() + 32
        if self.eta_text and width >= required + self.remaining.winfo_reqwidth():
            self.remaining.grid()
            required += self.remaining.winfo_reqwidth()
        else:
            self.remaining.grid_remove()
        if width >= required + self.hint.winfo_reqwidth() + 8:
            self.hint.grid()
        else:
            self.hint.grid_remove()

    def hide(self):
        if self.box.winfo_manager():
            self.box.pack_forget()
            self.status.pack(**self.layout)
        self.bar["value"] = 0
        self.pace = Pace()

    def end(self):
        self.active = False
        self.target = None
        self.hide()

    def begin(self, args=()):
        self.end()
        self.active = True
        if "--target-wait" in args:
            self.target = int(args[args.index("--target-wait")+1])
            if self.target > 0:
                self.show("wait", 0, self.target, initial=True)

    def feed(self, line, found=0):
        if not self.active:
            return
        sample = read_frames(line, self.target)
        if sample:
            self.show(*sample, found=found)
        elif line.startswith(("[校正]", "[Retry]", "[等待]", "[Waiting]")):
            self.hide()
            self.status.config(text=line.partition("]")[2].strip())
        elif line.startswith(("[成功]", "[Success]", "[失败]", "[Failed]", "[错误]", "[Error]")):
            self.hide()
            self.status.config(text=line.partition("]")[2].strip())

    def show(self, stage, value, total, found=0, initial=False):
        if not self.active or total <= 0:
            return
        L = self.L
        value = max(0, min(value, total))
        title = {"wait": L("等待目标", "Target"), "record": L("录制帧数", "Recording"),
                 "search": L("搜索目标", "Searching")}[stage]
        pct = (1000 * value // total) / 10
        self.labels = (title, f"{pct:.1f}%", L(f"{value:,} / {total:,} 帧",
                       f"{value:,} / {total:,} frames"), f"{value:,}/{total:,}")
        self.hint.config(text=L(f"已找到 {found:,} 个", f"{found:,} found") if stage == "search"
                         else L("请勿操作模拟器", "Do not touch VBA"))
        # A launch or checkpoint load is not a speed sample.
        eta = "" if initial else self.pace.eta(stage, value, total, time.monotonic())
        self.eta_text = L("预计剩余 ", "Est. left ") + eta if eta else ""
        self.remaining.config(text=self.eta_text)
        self.bar.configure(maximum=total, value=value)
        if not self.box.winfo_manager():
            self.status.pack_forget()
            self.box.pack(**self.layout)
        self._fit()
