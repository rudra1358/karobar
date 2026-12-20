# Generates Phase 0 static design mockups (two directions). Throwaway tool, not app code.
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

OUT = Path(sys.argv[1])


def inr(v, sym=True, dp=2):
    v = D(v).quantize(D(1).scaleb(-dp), rounding=ROUND_HALF_UP)
    neg = v < 0
    s = f"{abs(v):.{dp}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    out = whole + ("." + frac if frac else "")
    return ("−" if neg else "") + ("₹" if sym else "") + out


def qty(v, unit):
    v = D(v)
    s = inr(v, sym=False, dp=3).rstrip("0").rstrip(".") if v != v.to_integral() else inr(v, sym=False, dp=0)
    return f"{s} {unit}"


ICONS = {
    "home": '<path d="M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    "stock": '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
    "orders": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h3"/>',
    "tasks": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="m8 12 3 3 5-6"/>',
    "more": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "alert": '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3z"/><path d="M12 9v4M12 17h.01"/>',
    "truck": '<path d="M3 6h11v10H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
    "right": '<path d="m9 18 6-6-6-6"/>',
    "left": '<path d="m15 18-6-6 6-6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "users": '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0M16 4a4 4 0 0 1 0 8M22 21a7 7 0 0 0-5-6.7"/>',
    "chart": '<path d="M3 3v18h18M7 15v2M12 10v7M17 6v11"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9 7 7M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "in": '<path d="M12 3v12M7 10l5 5 5-5M5 21h14"/>',
    "out": '<path d="M12 21V9M7 14l5-5 5 5M5 3h14"/>',
    "receive": '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "download": '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
    "upload": '<path d="M12 15V3M7 8l5-5 5 5M4 21h16"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
    "dots": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "pay": '<rect x="2" y="6" width="20" height="13" rx="2"/><path d="M2 10h20M6 15h4"/>',
    "supplier": '<path d="M3 21V8l9-5 9 5v13"/><path d="M9 21v-6h6v6"/>',
}


def sprite():
    syms = "".join(
        f'<symbol id="i-{k}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{v}</symbol>'
        for k, v in ICONS.items()
    )
    return f'<svg width="0" height="0" style="position:absolute" aria-hidden="true">{syms}</svg>'


def ic(name, cls="ic"):
    return f'<svg class="{cls}" aria-hidden="true"><use href="#i-{name}"/></svg>'


# ---------- shared content ----------
BIZ = "Mahalaxmi Hardware"
CITY = "Anand"

T = {
    "en": dict(
        today="Today", date="Sun, 20 Dec 2026", attention="Needs attention",
        low="Items low on stock", overdue="Tasks overdue", late="Deliveries late",
        approve="Orders waiting for your approval", expected="Expected today",
        tasks_today="Today's tasks", recent="Recent activity", done_of="{d} of {t} done",
        nav=["Home", "Stock", "Orders", "Tasks", "More"], late_tag="Late", due_tag="Today",
        items="items", bags="bags", act1="Kiran received 80 bags cement", act2="Mahesh finished “Arrange shelf 3 in godown”",
        act3="You approved order PO/2026-27/0144", quick="Quick actions",
        q=["Stock in", "Stock out", "Receive goods"], view_all="View all", allclear="Everything else is up to date.",
        late_sub="2 days late", see="See list",
    ),
    "gu": dict(
        today="આજે", date="રવિ, 20 ડિસે 2026", attention="ધ્યાન આપવા જેવું",
        low="ઓછા સ્ટોકવાળી આઇટમ", overdue="મોડાં પડેલાં કામ", late="મોડી ડિલિવરી",
        approve="તમારી મંજૂરી બાકી હોય તેવા ઓર્ડર", expected="આજે આવનાર માલ",
        tasks_today="આજનાં કામ", recent="હમણાં શું થયું", done_of="{t} માંથી {d} પૂરાં",
        nav=["હોમ", "સ્ટોક", "ઓર્ડર", "કામ", "વધુ"], late_tag="મોડું", due_tag="આજે",
        items="આઇટમ", bags="બેગ", act1="કિરણે 80 બેગ સિમેન્ટ જમા કર્યો", act2="મહેશે “ગોડાઉનમાં શેલ્ફ 3 ગોઠવવી” પૂરું કર્યું",
        act3="તમે ઓર્ડર PO/2026-27/0144 મંજૂર કર્યો", quick="ઝડપી કામ",
        q=["સ્ટોક જમા", "સ્ટોક બહાર", "માલ મળ્યો"], view_all="બધું જુઓ", allclear="બાકી બધું બરાબર છે.",
        late_sub="2 દિવસ મોડું", see="યાદી જુઓ",
    ),
    "hi": dict(
        today="आज", date="रवि, 20 दिस 2026", attention="इन पर ध्यान दें",
        low="कम स्टॉक वाले आइटम", overdue="देर हो चुके काम", late="देर से आई डिलीवरी",
        approve="आपकी मंज़ूरी के लिए रुके ऑर्डर", expected="आज आने वाला माल",
        tasks_today="आज के काम", recent="अभी क्या हुआ", done_of="{t} में से {d} पूरे",
        nav=["होम", "स्टॉक", "ऑर्डर", "काम", "और"], late_tag="देरी", due_tag="आज",
        items="आइटम", bags="बैग", act1="किरण ने 80 बैग सीमेंट जमा किया", act2="महेश ने “गोदाम में शेल्फ 3 जमाना” पूरा किया",
        act3="आपने ऑर्डर PO/2026-27/0144 मंज़ूर किया", quick="जल्दी के काम",
        q=["स्टॉक जमा", "स्टॉक बाहर", "माल मिला"], view_all="सब देखें", allclear="बाकी सब ठीक है।",
        late_sub="2 दिन देरी", see="सूची देखें",
    ),
}
PEOPLE = {"en": ["Mahesh", "Kiran", "Salim", "Pooja"], "gu": ["મહેશ", "કિરણ", "સલીમ", "પૂજા"], "hi": ["महेश", "किरण", "सलीम", "पूजा"]}
TASKS = [(1, 3), (2, 2), (0, 4), (1, 1)]

ITEMS = [
    ("ITM-0001", "Cement OPC 53 grade (50 kg)", "સિમેન્ટ 53 ગ્રેડ", "Cement", "bag", "86", "100", "372.00"),
    ("ITM-0002", "Wall putty (40 kg)", "વૉલ પુટ્ટી", "Paint", "bag", "42", "20", "690.00"),
    ("ITM-0003", "PVC pipe 1 inch (6 m)", "પીવીસી પાઇપ 1 ઇંચ", "Plumbing", "pcs", "14", "40", "405.50"),
    ("ITM-0004", "Ball valve ½ inch, brass", "બૉલ વાલ્વ ½ ઇંચ", "Plumbing", "pcs", "63", "30", "182.40"),
    ("ITM-0005", "Teflon tape 12 mm", "ટેફલોન ટેપ", "Plumbing", "roll", "0", "100", "9.60"),
    ("ITM-0006", "GI binding wire 20 gauge", "બાંધવાનો તાર", "Hardware", "kg", "37.5", "25", "78.00"),
    ("ITM-0007", "Emulsion paint, white (20 L)", "સફેદ ઇમલ્શન કલર", "Paint", "pcs", "9", "6", "3240.00"),
    ("ITM-0008", "Wood screw 1½ inch (box of 100)", "લાકડાના સ્ક્રૂ", "Hardware", "box", "25", "10", "118.00"),
    ("ITM-0009", "Hacksaw blade 12 inch", "આરી બ્લેડ", "Tools", "pcs", "140", "50", "21.50"),
    ("ITM-0010", "Sand paper 120 grit", "રેગમાલ 120", "Paint", "pcs", "18", "50", "11.00"),
    ("ITM-0011", "CPVC elbow ¾ inch", "સીપીવીસી એલ્બો ¾", "Plumbing", "pcs", "220", "100", "14.25"),
    ("ITM-0012", "Cement OPC 43 grade (50 kg)", "સિમેન્ટ 43 ગ્રેડ", "Cement", "bag", "120", "80", "355.00"),
]

PO_LINES = [
    ("PVC pipe 1 inch (6 m)", "પીવીસી પાઇપ 1 ઇંચ", "14 pcs", "412.00", "12 Nov", "100", "pcs", "410.00", 18),
    ("Ball valve ½ inch, brass", "બૉલ વાલ્વ ½ ઇંચ", "63 pcs", "185.00", "12 Nov", "50", "pcs", "185.00", 18),
    ("Teflon tape 12 mm", "ટેફલોન ટેપ", "0 roll", "9.75", "28 Oct", "200", "roll", "9.75", 18),
]


def po_math():
    rows, sub, tax = [], D(0), D(0)
    for ln in PO_LINES:
        amt = (D(ln[5]) * D(ln[7])).quantize(D("0.01"))
        t = (amt * ln[8] / 100).quantize(D("0.01"), ROUND_HALF_UP)
        rows.append((ln, amt, t))
        sub += amt
        tax += t
    half = (tax / 2).quantize(D("0.01"))
    return rows, sub, half, tax - half, sub + tax


FONTFACE = """
@font-face{font-family:"Anek";src:url("../../fonts/AnekLatin-VF.ttf");font-weight:100 800;font-display:swap}
@font-face{font-family:"Anek";src:url("../../fonts/AnekDevanagari-VF.ttf");font-weight:100 800;font-display:swap;unicode-range:U+0900-097F,U+A8E0-A8FF,U+200C-200D,U+25CC}
@font-face{font-family:"Anek";src:url("../../fonts/AnekGujarati-VF.ttf");font-weight:100 800;font-display:swap;unicode-range:U+0A80-0AFF,U+200C-200D,U+25CC}
"""

CANVAS_CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body.canvas{margin:0;background:#E6E3DC;color:#222;font-family:"Anek",sans-serif}
.canvas-head{padding:28px 40px 8px;max-width:1400px}
.canvas-head h1{font-size:26px;margin:0 0 4px;font-weight:600}
.canvas-head p{margin:0 0 6px;max-width:80ch;line-height:1.55}
.canvas-head a{color:#1F4A7A}
.row{display:flex;gap:40px;padding:20px 40px 40px;align-items:flex-start;flex-wrap:wrap}
.frame-wrap>.cap{font-size:14px;margin:0 0 8px;color:#444;font-weight:500}
.frame{border:1px solid #9c978c;background:#fff;overflow:auto;position:relative;scrollbar-width:none}
.frame.mobile{width:360px;height:780px}
.frame.desktop{width:1280px;height:800px}
.frame :focus-visible{outline-offset:2px}
"""

# ======================= DIRECTION A: KHATA =======================
CSS_A = """
:root{
 --paper:#F7F5EF;--surface:#FFFDF8;--ink:#1E2430;--ink-2:#4B5261;--muted:#6A7080;
 --rule:#DDD8CB;--rule-strong:#B7B0A0;--primary:#1F4A7A;--primary-ink:#fff;--primary-hover:#173A61;
 --danger:#A3311E;--danger-bg:#F8E6E1;--warn:#7A5300;--warn-bg:#FAEFD3;--ok:#2D6A3A;--ok-bg:#E3F0E2;
 --focus:#1F4A7A;--r:4px;--fs:16px;--lh:1.55;
}
.a{font-family:"Anek",sans-serif;font-size:var(--fs);line-height:var(--lh);color:var(--ink);background:var(--paper);font-variant-numeric:tabular-nums}
.a:lang(gu),.a [lang="gu"]{font-family:"Anek",sans-serif}
.a:lang(gu),.a:lang(hi){line-height:1.65}
.a h1,.a h2,.a h3{margin:0;font-weight:600}
.a a{color:var(--primary)}
.a .ic{width:18px;height:18px;flex:none}
.a .tn{font-variant-numeric:tabular-nums}
.a .muted{color:var(--muted)}
.a .btn{display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:0 16px;border-radius:var(--r);border:1px solid var(--rule-strong);background:var(--surface);color:var(--ink);font:inherit;font-weight:600;text-decoration:none;cursor:pointer}
.a .btn.primary{background:var(--primary);border-color:var(--primary);color:var(--primary-ink)}
.a .btn.small{min-height:36px;padding:0 12px;font-size:15px}
.a .tag{display:inline-flex;align-items:center;gap:4px;font-size:13px;font-weight:600;padding:0 6px;border-radius:3px;line-height:22px;white-space:nowrap}
.a .tag .ic{width:14px;height:14px}
.a .tag.low{color:var(--warn);background:var(--warn-bg)}
.a .tag.out{color:var(--danger);background:var(--danger-bg)}
.a .tag.ok{color:var(--ok);background:var(--ok-bg)}
.a .tag.late{color:var(--danger);background:var(--danger-bg)}
.a .tag.plain{color:var(--ink-2);background:#ECE8DD}
/* mobile shell */
.a.m{min-height:100%;display:flex;flex-direction:column}
.a .m-top{display:flex;align-items:center;gap:10px;padding:10px 12px;background:var(--surface);border-bottom:1px solid var(--rule);position:sticky;top:0;z-index:2}
.a .logo{width:34px;height:34px;border-radius:3px;background:#E9E2CF;color:#6B4F12;display:grid;place-items:center;font-weight:700;font-size:14px;flex:none}
.a .biz b{display:block;font-size:16px;line-height:1.2}
.a .biz small{color:var(--muted);font-size:13px}
.a .icon-btn{margin-left:auto;position:relative;width:44px;height:44px;display:grid;place-items:center;border:0;background:none;color:var(--ink);border-radius:var(--r)}
.a .icon-btn .ic{width:22px;height:22px}
.a .badge{position:absolute;top:6px;right:5px;background:var(--danger);color:#fff;font-size:11px;font-weight:700;min-width:18px;height:18px;border-radius:9px;display:grid;place-items:center;padding:0 4px}
.a .m-main{flex:1;padding:0 0 12px}
.a .dateline{display:flex;align-items:baseline;justify-content:space-between;padding:14px 14px 6px}
.a .dateline h1{font-size:22px}
.a .dateline span{color:var(--muted);font-size:14px}
.a .sec{margin-top:14px}
.a .sec>h2{font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-2);padding:0 14px 6px;border-bottom:2px solid var(--ink);margin:0 14px;padding-left:0;padding-right:0;display:flex;justify-content:space-between}
.a:lang(gu) .sec>h2,.a:lang(hi) .sec>h2{text-transform:none;letter-spacing:0;font-size:15px}
.a .sec>h2 a{font-size:14px;text-transform:none;letter-spacing:0;font-weight:500}
.a .ledger{list-style:none;margin:0 14px;padding:0}
.a .ledger li{border-bottom:1px solid var(--rule)}
.a .ledger a{display:flex;align-items:center;gap:10px;min-height:52px;color:var(--ink);text-decoration:none;padding:6px 0}
.a .ledger .lbl{flex:1;line-height:1.3}
.a .ledger .n{font-size:22px;font-weight:600;min-width:2ch;text-align:right}
.a .ledger .n.bad{color:var(--danger)}
.a .ledger .ic.chev{color:var(--muted);width:16px;height:16px}
.a .ledger .ic.lead{color:var(--ink-2)}
.a .rows{list-style:none;margin:0 14px;padding:0}
.a .rows li{display:flex;gap:10px;padding:10px 0;border-bottom:1px solid var(--rule);align-items:flex-start}
.a .rows .main{flex:1;min-width:0}
.a .rows .main b{font-weight:600;display:block;line-height:1.3}
.a .rows .main small{color:var(--muted);font-size:14px}
.a .rows time{font-size:14px;color:var(--muted);min-width:42px}
.a table.mini{width:calc(100% - 28px);margin:0 14px;border-collapse:collapse}
.a table.mini td{padding:9px 0;border-bottom:1px solid var(--rule)}
.a table.mini td.r{text-align:right}
.a .bar{height:6px;background:#ECE8DD;border-radius:2px;margin-top:4px;overflow:hidden}
.a .bar i{display:block;height:100%;background:var(--ok)}
.a .m-bottom{position:sticky;bottom:0;display:grid;grid-template-columns:repeat(5,1fr);background:var(--surface);border-top:1px solid var(--rule-strong);z-index:2}
.a .m-bottom a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:58px;font-size:12.5px;color:var(--ink-2);text-decoration:none;font-weight:500}
.a .m-bottom a .ic{width:22px;height:22px}
.a .m-bottom a[aria-current]{color:var(--primary);font-weight:700;box-shadow:inset 0 3px 0 var(--primary)}
/* desktop shell */
.a.d{display:grid;grid-template-columns:216px 1fr;min-height:100%}
.a .side{background:#F0EDE4;border-right:1px solid var(--rule);padding:12px 0;display:flex;flex-direction:column}
.a .side .biz{display:flex;gap:10px;align-items:center;padding:4px 14px 14px;border-bottom:1px solid var(--rule)}
.a .side nav{padding:8px 0}
.a .side nav a{display:flex;align-items:center;gap:10px;padding:0 14px;min-height:38px;color:var(--ink);text-decoration:none;font-weight:500;font-size:15.5px}
.a .side nav a[aria-current]{background:var(--surface);color:var(--primary);font-weight:700;box-shadow:inset 3px 0 0 var(--primary)}
.a .side nav .sub{padding-left:42px;min-height:32px;font-weight:400;font-size:15px}
.a .side nav .sub[aria-current]{box-shadow:none;background:none;color:var(--primary);font-weight:600}
.a .side .foot{margin-top:auto;padding:10px 14px;font-size:14px;color:var(--muted);border-top:1px solid var(--rule)}
.a .d-main{display:flex;flex-direction:column;min-width:0}
.a .topbar{display:flex;align-items:center;gap:12px;padding:10px 24px;border-bottom:1px solid var(--rule);background:var(--surface)}
.a .gsearch{display:flex;align-items:center;gap:8px;border:1px solid var(--rule-strong);border-radius:var(--r);padding:0 10px;height:38px;width:380px;color:var(--muted);background:#fff}
.a kbd{font:inherit;font-size:12px;border:1px solid var(--rule-strong);border-bottom-width:2px;border-radius:3px;padding:0 5px;color:var(--ink-2);background:var(--surface)}
.a .gsearch kbd{margin-left:auto}
.a .topbar .right{margin-left:auto;display:flex;align-items:center;gap:6px}
.a .page{padding:16px 24px 24px}
.a .crumb{font-size:14px;color:var(--muted);margin-bottom:2px}
.a .crumb a{color:var(--muted)}
.a .phead{display:flex;align-items:flex-end;gap:12px;margin-bottom:12px}
.a .phead h1{font-size:24px;line-height:1.2}
.a .phead .count{color:var(--muted);font-size:15px;margin-left:4px;font-weight:400}
.a .phead .acts{margin-left:auto;display:flex;gap:8px}
.a .purpose{color:var(--ink-2);font-size:14.5px;margin:-6px 0 12px}
.a .filters{display:flex;gap:10px;align-items:center;padding:10px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);margin-bottom:0}
.a .field{display:flex;align-items:center;gap:6px;border:1px solid var(--rule-strong);background:#fff;border-radius:var(--r);height:38px;padding:0 10px;font-size:15px;color:var(--ink)}
.a .field.search{width:300px;color:var(--muted)}
.a .field select,.a select.field{border:0;font:inherit;background:none;color:inherit}
.a label.chk{display:flex;gap:6px;align-items:center;font-size:15px;white-space:nowrap}
.a label.chk input{width:18px;height:18px;accent-color:var(--primary)}
.a .filters .end{margin-left:auto;color:var(--muted);font-size:14px}
.a table.reg{width:100%;border-collapse:collapse;font-size:15px;background:var(--surface)}
.a table.reg th{position:sticky;top:0;background:#EFEBE1;text-align:left;font-weight:600;font-size:13.5px;color:var(--ink-2);padding:7px 10px;border-bottom:1px solid var(--rule-strong);white-space:nowrap}
.a table.reg td{padding:6px 10px;border-bottom:1px solid var(--rule);vertical-align:top;line-height:1.35}
.a table.reg .r{text-align:right;white-space:nowrap}
.a table.reg tbody tr:hover{background:#F6F1E3}
.a table.reg .it a{color:var(--ink);font-weight:600;text-decoration:none}
.a table.reg .it a:hover{text-decoration:underline;color:var(--primary)}
.a table.reg .it small{display:block;color:var(--muted);font-family:"Anek",sans-serif;font-size:14px}
.a table.reg .code{color:var(--muted);font-size:14px}
.a table.reg tfoot td{border-top:1px solid var(--ink);border-bottom:3px double var(--ink);font-weight:600;padding:8px 10px}
.a .pager{display:flex;align-items:center;gap:8px;justify-content:flex-end;padding:12px 0;font-size:14.5px}
/* PO mobile */
.a .m-head{display:flex;align-items:center;gap:4px;padding:6px 6px;background:var(--surface);border-bottom:1px solid var(--rule);position:sticky;top:0;z-index:2}
.a .m-head h1{font-size:18px}
.a .m-head .icon-btn{margin-left:0}
.a .m-head .tag{margin-left:auto;margin-right:8px}
.a .po-meta{padding:10px 14px;background:var(--surface);border-bottom:1px solid var(--rule)}
.a .po-meta .sup{display:flex;justify-content:space-between;align-items:flex-start}
.a .po-meta .sup b{font-size:17px;display:block}
.a .po-meta dl{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;margin:8px 0 0;font-size:14.5px}
.a .po-meta dt{color:var(--muted)}
.a .po-meta dd{margin:0}
.a .lines{margin:0;padding:0;list-style:none}
.a .line{padding:10px 14px;border-bottom:1px solid var(--rule)}
.a .line .top{display:flex;gap:8px}
.a .line .sn{color:var(--muted);min-width:18px}
.a .line .nm{flex:1;line-height:1.3}
.a .line .nm b{font-weight:600}
.a .line .nm small{display:block;color:var(--muted);font-size:14px}
.a .line .hint{font-size:13.5px;color:var(--ink-2);margin:4px 0 6px 26px}
.a .line .hint .low{color:var(--danger);font-weight:600}
.a .calc{display:grid;grid-template-columns:1fr auto 1fr;gap:6px;align-items:end;margin-left:26px}
.a .calc label{font-size:13px;color:var(--ink-2);display:block}
.a .calc input{width:100%;height:44px;border:1px solid var(--rule-strong);border-radius:var(--r);padding:0 8px;font:inherit;font-size:17px;text-align:right;background:#fff;font-variant-numeric:tabular-nums}
.a .calc .x{padding-bottom:10px;color:var(--muted)}
.a .line .amt{display:flex;justify-content:space-between;margin:6px 0 0 26px;font-size:14.5px}
.a .line .amt b{font-size:16px}
.a .add{margin:12px 14px}
.a .add .field{height:46px;width:100%}
.a .totals{margin:6px 14px 14px;font-size:15px}
.a .totals div{display:flex;justify-content:space-between;padding:4px 0}
.a .totals .gt{border-top:1px solid var(--ink);border-bottom:3px double var(--ink);font-weight:700;font-size:17px;margin-top:4px;padding:6px 0}
.a .totals small{color:var(--muted)}
.a .sticky{position:sticky;bottom:0;background:var(--surface);border-top:1px solid var(--rule-strong);padding:8px 12px;display:flex;gap:8px;align-items:center;z-index:2}
.a .sticky .sum{flex:1;line-height:1.2}
.a .sticky .sum small{display:block;color:var(--muted);font-size:13px}
.a .sticky .sum b{font-size:18px}
"""


def a_mobile_nav(lang, cur):
    t = T[lang]
    keys = ["home", "stock", "orders", "tasks", "more"]
    return '<nav class="m-bottom" aria-label="Main">' + "".join(
        f'<a href="#"{" aria-current=page" if k == cur else ""}>{ic(k)}<span>{t["nav"][i]}</span></a>' for i, k in enumerate(keys)
    ) + "</nav>"


def a_home(lang):
    t = T[lang]
    ppl = PEOPLE[lang]
    att = [("stock", t["low"], 4, True), ("clock", t["overdue"], 3, True), ("truck", t["late"], 1, True), ("orders", t["approve"], 2, False)]
    att_html = "".join(
        f'<li><a href="#">{ic(i, "ic lead")}<span class="lbl">{l}</span><span class="n{" bad" if bad else ""}">{n}</span>{ic("right", "ic chev")}</a></li>'
        for i, l, n, bad in att
    )
    exp = [
        ("Navkar Cement Agency", "PO/2026-27/0145", f"120 {t['bags']}", t["due_tag"], "plain"),
        ("Sardar Pipe Depot", "PO/2026-27/0139", f"4 {t['items']}", t["late_sub"], "late"),
    ]
    exp_html = "".join(
        f'<li>{ic("truck")}<div class="main"><b>{s}</b><small>{po} · {q}</small></div><span class="tag {c}">{ic("alert") if c == "late" else ""}{tag}</span></li>'
        for s, po, q, tag, c in exp
    )
    tasks = "".join(
        f'<tr><td>{p}</td><td class="r"><span class="muted">{t["done_of"].format(d=d, t=n)}</span><div class="bar"><i style="width:{int(100*d/n)}%"></i></div></td></tr>'
        for p, (d, n) in zip(ppl, TASKS)
    )
    acts = [("10:42", t["act1"]), ("09:15", t["act2"]), ("08:50", t["act3"])]
    act_html = "".join(f'<li><time>{tm}</time><div class="main">{x}</div></li>' for tm, x in acts)
    return f"""<div class="a m" lang="{lang}">
<header class="m-top"><span class="logo">MH</span><div class="biz"><b>{BIZ}</b><small>{CITY}</small></div>
<button class="icon-btn" aria-label="Notifications">{ic("bell")}<span class="badge">3</span></button></header>
<main class="m-main">
<div class="dateline"><h1>{t["today"]}</h1><span>{t["date"]}</span></div>
<section class="sec"><h2>{t["attention"]}</h2><ul class="ledger">{att_html}</ul></section>
<section class="sec"><h2>{t["expected"]}</h2><ul class="rows">{exp_html}</ul></section>
<section class="sec"><h2>{t["tasks_today"]}<a href="#">{t["view_all"]}</a></h2><table class="mini"><tbody>{tasks}</tbody></table></section>
<section class="sec"><h2>{t["recent"]}</h2><ul class="rows">{act_html}</ul></section>
</main>{a_mobile_nav(lang, "home")}</div>"""


def stock_tag(q, r, cls_low="low", cls_out="out"):
    q, r = D(q), D(r)
    if q <= 0:
        return f'<span class="tag {cls_out}">{ic("x")}Out of stock</span>'
    if q < r:
        return f'<span class="tag {cls_low}">{ic("alert")}Low</span>'
    return ""


def a_items():
    rows, total = [], D(0)
    for code, nm, loc, cat, unit, q, r, cost in ITEMS:
        val = (D(q) * D(cost)).quantize(D("0.01"))
        total += val
        rows.append(
            f'<tr><td class="code">{code}</td><td class="it"><a href="#">{nm}</a><small lang="gu">{loc}</small></td><td>{cat}</td>'
            f'<td class="r">{qty(q, unit)}</td><td>{stock_tag(q, r)}</td><td class="r muted">{qty(r, unit)}</td><td class="r">{inr(cost)}</td><td class="r">{inr(val)}</td></tr>'
        )
    nav = [("home", "Home", False), ("stock", "Stock", True), ("orders", "Purchases", False), ("tasks", "Tasks", False), ("chart", "Reports", False), ("users", "Team", False), ("settings", "Settings", False)]
    nav_html = ""
    for k, l, cur in nav:
        nav_html += f'<a href="#"{" aria-current=true" if cur else ""}>{ic(k)}{l}</a>'
        if k == "stock":
            nav_html += '<a href="#" class="sub" aria-current="page">Items</a><a href="#" class="sub">Stock in / out</a><a href="#" class="sub">Count</a><a href="#" class="sub">Transfers</a>'
    return f"""<div class="a d" lang="en">
<aside class="side"><div class="biz"><span class="logo">MH</span><div><b>{BIZ}</b><small class="muted">{CITY} · Owner</small></div></div>
<nav aria-label="Main">{nav_html}</nav><div class="foot">{ic("help")} Help · English ▾</div></aside>
<div class="d-main">
<div class="topbar"><div class="gsearch">{ic("search")}<span>Search items, suppliers, orders, tasks</span><kbd>/</kbd></div>
<div class="right"><button class="btn small">{ic("plus")}New</button><button class="icon-btn" aria-label="Notifications" style="margin:0">{ic("bell")}<span class="badge">3</span></button><span class="muted" style="font-size:14px">Ramesh Patel</span></div></div>
<div class="page">
<div class="crumb"><a href="#">Stock</a> / Items</div>
<div class="phead"><h1>Items <span class="count">412 items</span></h1><div class="acts"><button class="btn small">{ic("upload")}Import</button><button class="btn small">{ic("download")}Export</button><button class="btn primary">{ic("plus")}Add item <kbd style="background:transparent;color:#fff;border-color:#ffffff88">N</kbd></button></div></div>
<p class="purpose">Everything you keep in stock, how much you have, and what it is worth.</p>
<div class="filters"><div class="field search">{ic("search")}Name, Gujarati name or code</div>
<label class="field">Category <select><option>All</option></select></label>
<label class="field">Location <select><option>All locations</option></select></label>
<label class="chk"><input type="checkbox"> Low stock only</label>
<label class="chk"><input type="checkbox"> Show archived</label>
<span class="end">Sort: Item name ▾</span></div>
<table class="reg"><thead><tr><th>Code</th><th>Item</th><th>Category</th><th class="r">In stock</th><th></th><th class="r">Reorder at</th><th class="r">Avg cost</th><th class="r">Stock value</th></tr></thead>
<tbody>{"".join(rows)}</tbody>
<tfoot><tr><td colspan="7">Total for these 12 items</td><td class="r">{inr(total)}</td></tr></tfoot></table>
<div class="pager"><span class="muted">1–12 of 412</span><button class="btn small" disabled>{ic("left")}Previous</button><button class="btn small">Next{ic("right")}</button></div>
</div></div></div>"""


def a_po():
    rows, sub, cg, sg, gt = po_math()
    lines = ""
    for i, ((nm, loc, stock, last, when, q, unit, rate, g), amt, tax) in enumerate(rows, 1):
        lowcls = ' class="low"' if stock.startswith("0") or stock.startswith("14") else ""
        lines += f"""<li class="line"><div class="top"><span class="sn">{i}.</span><div class="nm"><b>{nm}</b><small lang="gu">{loc}</small></div>
<button class="icon-btn" style="width:36px;height:36px;margin:-6px -6px 0 0" aria-label="Remove line">{ic("trash")}</button></div>
<div class="hint">In stock <span{lowcls}>{stock}</span> · Last rate {inr(last)} ({when})</div>
<div class="calc"><div><label>Qty ({unit})</label><input inputmode="decimal" value="{q}"></div><span class="x">×</span><div><label>Rate ₹</label><input inputmode="decimal" value="{rate}"></div></div>
<div class="amt"><span class="muted">GST {g}% · {inr(tax)}</span><b>{inr(amt)}</b></div></li>"""
    return f"""<div class="a m" lang="en">
<header class="m-head"><button class="icon-btn" aria-label="Back">{ic("left")}</button><h1>New order</h1><span class="tag plain">Draft</span></header>
<main class="m-main" style="padding-bottom:0">
<div class="po-meta"><div class="sup"><div><small class="muted">Supplier</small><b>Sardar Pipe Depot</b><small class="muted">Vadodara, Gujarat · Pays in 30 days</small></div><a href="#" style="font-size:15px">Change</a></div>
<dl><dt>Order date</dt><dd>20/12/2026</dd><dt>Expected by</dt><dd>23/12/2026 <a href="#">Edit</a></dd><dt>Deliver to</dt><dd>Main godown, Anand</dd><dt>Tax</dt><dd>CGST + SGST (same state)</dd></dl></div>
<ul class="lines">{lines}</ul>
<div class="add"><div class="field">{ic("search")}<span class="muted">Add item: type 2 letters of the name</span></div></div>
<div class="totals"><div><span>Subtotal (3 items)</span><span>{inr(sub)}</span></div><div><span>CGST 9%</span><span>{inr(cg)}</span></div><div><span>SGST 9%</span><span>{inr(sg)}</span></div><div><span>Round off</span><span>{inr(0)}</span></div>
<div class="gt"><span>Total</span><span>{inr(gt)}</span></div><small>Tax shown is an estimate; the supplier's tax invoice is final.</small></div>
</main>
<div class="sticky"><div class="sum"><small>Total, 3 items</small><b>{inr(gt)}</b></div><button class="btn">Save draft</button><button class="btn primary">Send to supplier</button></div></div>"""


# ======================= DIRECTION B: COUNTER =======================
CSS_B = """
:root{
 --page:#F1F3F5;--surface:#FFFFFF;--ink:#0F1B27;--ink-2:#3C4855;--muted:#56626E;
 --border:#C3CBD3;--border-strong:#0F1B27;--primary:#1D4E89;--primary-hover:#163D6C;
 --danger:#B0261C;--danger-bg:#FCE9E7;--warn:#6E4A00;--warn-bg:#FFF1C7;--ok:#1E6B34;--ok-bg:#E2F2E5;
 --focus:#FFBF47;--r:6px;--fs:17px;--lh:1.55;
}
.b{font-family:"Anek",sans-serif;font-size:var(--fs);line-height:var(--lh);color:var(--ink);background:var(--page)}
.b:lang(gu),.b [lang="gu"]{font-family:"Anek",sans-serif}
.b:lang(gu),.b:lang(hi){line-height:1.7}
.b h1,.b h2,.b h3{margin:0;font-weight:700}
.b a{color:var(--primary);text-underline-offset:3px}
.b .ic{width:20px;height:20px;flex:none}
.b .num{font-variant-numeric:tabular-nums}
.b .muted{color:var(--muted)}
.b :focus-visible{outline:3px solid var(--focus);box-shadow:0 0 0 6px var(--ink);outline-offset:0}
.b .btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:48px;padding:0 18px;border-radius:var(--r);border:2px solid var(--ink);background:var(--surface);color:var(--ink);font:inherit;font-weight:600;text-decoration:none;cursor:pointer}
.b .btn.primary{background:var(--primary);border-color:var(--primary);color:#fff;box-shadow:0 2px 0 #0B2A4F}
.b .btn.small{min-height:40px;padding:0 14px;font-size:16px;border-width:1px;border-color:var(--border)}
.b .tag{display:inline-flex;align-items:center;gap:5px;font-size:14px;font-weight:700;padding:1px 8px;border-radius:4px;white-space:nowrap}
.b .tag .ic{width:15px;height:15px}
.b .tag.low{color:var(--warn);background:var(--warn-bg)}
.b .tag.out{color:var(--danger);background:var(--danger-bg)}
.b .tag.ok{color:var(--ok);background:var(--ok-bg)}
.b .tag.late{color:var(--danger);background:var(--danger-bg)}
.b .tag.plain{color:var(--ink-2);background:#E3E8ED}
/* mobile */
.b.m{min-height:100%;display:flex;flex-direction:column}
.b .m-top{display:flex;align-items:center;gap:10px;padding:10px 14px;background:var(--primary);color:#fff;position:sticky;top:0;z-index:2}
.b .m-top b{font-size:17px;line-height:1.2;display:block}
.b .m-top small{opacity:.85;font-size:14px}
.b .icon-btn{margin-left:auto;position:relative;width:48px;height:48px;display:grid;place-items:center;border:0;background:none;color:inherit;border-radius:var(--r)}
.b .icon-btn .ic{width:24px;height:24px}
.b .badge{position:absolute;top:6px;right:6px;background:#fff;color:var(--danger);font-size:12px;font-weight:800;min-width:19px;height:19px;border-radius:10px;display:grid;place-items:center;padding:0 4px}
.b .m-main{flex:1;padding:16px 14px 20px}
.b .hello h1{font-size:26px;line-height:1.25}
.b .hello p{margin:2px 0 0;color:var(--muted)}
.b .sec{margin-top:22px}
.b .sec>h2{font-size:19px;margin-bottom:8px}
.b .alist{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.b .alist a{display:flex;align-items:center;gap:12px;background:var(--surface);border:1px solid var(--border);border-radius:var(--r);padding:10px 12px;min-height:60px;text-decoration:none;color:var(--ink)}
.b .alist .big{font-size:28px;font-weight:700;min-width:36px;text-align:center;line-height:1}
.b .alist .big.bad{color:var(--danger)}
.b .alist .t{flex:1;line-height:1.3;font-weight:600}
.b .alist .t small{display:block;font-weight:400;color:var(--primary);text-decoration:underline;text-underline-offset:3px;font-size:15px;margin-top:2px}
.b .alist .chev{color:var(--muted)}
.b .qa{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.b .qa a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;min-height:76px;background:var(--surface);border:2px solid var(--primary);border-radius:var(--r);color:var(--primary);text-decoration:none;font-weight:700;font-size:15px;text-align:center;line-height:1.2;padding:6px}
.b .qa .ic{width:24px;height:24px}
.b .panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--r)}
.b .panel .r{display:flex;align-items:center;gap:12px;padding:12px;border-bottom:1px solid var(--border)}
.b .panel .r:last-child{border-bottom:0}
.b .panel .r .main{flex:1;min-width:0;line-height:1.35}
.b .panel .r .main b{display:block}
.b .panel .r .main small{color:var(--muted);font-size:15px}
.b .who{display:flex;justify-content:space-between;align-items:center}
.b .dots{display:flex;gap:4px}
.b .dots i{width:14px;height:14px;border-radius:3px;border:2px solid var(--ok)}
.b .dots i.f{background:var(--ok)}
.b .m-bottom{position:sticky;bottom:0;display:grid;grid-template-columns:repeat(5,1fr);background:var(--surface);border-top:2px solid var(--ink);z-index:2}
.b .m-bottom a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:62px;font-size:13.5px;color:var(--ink-2);text-decoration:none;font-weight:600}
.b .m-bottom a .ic{width:24px;height:24px}
.b .m-bottom a[aria-current]{color:var(--primary);text-decoration:underline;text-decoration-thickness:3px;text-underline-offset:5px}
/* desktop */
.b.d{display:flex;flex-direction:column;min-height:100%}
.b .hdr{display:flex;align-items:center;gap:20px;background:var(--primary);color:#fff;padding:0 28px;height:60px}
.b .hdr b{font-size:18px}
.b .hdr nav{display:flex;gap:4px;height:100%}
.b .hdr nav a{color:#fff;text-decoration:none;display:flex;align-items:center;gap:8px;padding:0 12px;font-weight:600;font-size:16px;border-bottom:4px solid transparent}
.b .hdr nav a[aria-current]{border-bottom-color:#fff;background:#ffffff1a}
.b .hdr .right{margin-left:auto;display:flex;align-items:center;gap:12px;font-size:15px}
.b .hdr .s{display:flex;align-items:center;gap:8px;background:#fff;color:var(--muted);border-radius:var(--r);height:40px;padding:0 12px;width:280px}
.b .subnav{display:flex;gap:24px;padding:0 28px;background:var(--surface);border-bottom:1px solid var(--border)}
.b .subnav a{padding:12px 0;color:var(--ink);text-decoration:none;font-weight:600;border-bottom:3px solid transparent}
.b .subnav a[aria-current]{border-bottom-color:var(--primary);color:var(--primary)}
.b .wrap{padding:20px 28px;display:grid;grid-template-columns:260px 1fr;gap:24px;align-items:start}
.b .phead{grid-column:1/-1;display:flex;align-items:flex-end;gap:16px}
.b .phead h1{font-size:32px;line-height:1.15}
.b .phead p{margin:4px 0 0;color:var(--muted)}
.b .phead .acts{margin-left:auto;display:flex;gap:10px;align-items:center}
.b .phead .more{color:var(--primary);font-weight:600}
.b .fpanel{background:var(--surface);border:1px solid var(--border);border-radius:var(--r);padding:16px}
.b .fpanel h2{font-size:20px;margin-bottom:10px}
.b .fpanel fieldset{border:0;padding:0;margin:0 0 16px}
.b .fpanel legend{font-weight:700;margin-bottom:6px;font-size:16px}
.b .fpanel label{display:flex;gap:10px;align-items:center;min-height:36px;font-size:16px}
.b .fpanel input[type=checkbox],.b .fpanel input[type=radio]{width:22px;height:22px;accent-color:var(--primary)}
.b .tin{display:block;width:100%;height:44px;border:2px solid var(--ink);border-radius:var(--r);padding:0 10px;font:inherit;background:#fff}
.b .fpanel .lbl{font-weight:700;display:block;margin-bottom:4px;font-size:16px}
.b .fpanel .hint{color:var(--muted);font-size:15px;margin:-2px 0 6px}
.b .chips{display:flex;gap:8px;align-items:center;margin-bottom:10px;flex-wrap:wrap;font-size:16px}
.b .chip{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--border);background:var(--surface);border-radius:4px;padding:2px 8px;font-weight:600}
.b .chip .ic{width:16px;height:16px}
.b table.t{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--border);font-size:16px}
.b table.t th{position:sticky;top:0;background:var(--surface);text-align:left;font-size:15px;padding:12px 14px;border-bottom:2px solid var(--ink);white-space:nowrap}
.b table.t td{padding:11px 14px;border-bottom:1px solid var(--border);vertical-align:middle;line-height:1.35}
.b table.t .r{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.b table.t tbody tr:hover{background:#F6F8FA}
.b table.t .it a{font-weight:700}
.b table.t .it small{display:block;color:var(--muted);font-family:"Anek",sans-serif;font-size:15px}
.b table.t .st{display:flex;flex-direction:column;align-items:flex-end;gap:2px}
.b .pager{display:flex;justify-content:space-between;align-items:center;padding:14px 0;font-size:16px}
/* PO */
.b .m-head{display:flex;align-items:center;gap:4px;padding:4px 6px;background:var(--surface);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:2}
.b .m-head h1{font-size:20px}
.b .m-head .icon-btn{margin-left:0}
.b .m-head .tag{margin-left:auto;margin-right:10px}
.b .step{background:var(--surface);border:1px solid var(--border);border-radius:var(--r);margin-bottom:14px}
.b .step>h2{display:flex;align-items:center;gap:10px;font-size:18px;padding:12px 14px;border-bottom:1px solid var(--border)}
.b .step>h2 .n{width:28px;height:28px;border-radius:50%;background:var(--ink);color:#fff;display:grid;place-items:center;font-size:15px}
.b .step>h2 .n.done{background:var(--ok)}
.b .step>h2 a{margin-left:auto;font-size:16px;font-weight:600}
.b .step .body{padding:12px 14px}
.b .step dl{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin:0;font-size:16px}
.b .step dt{color:var(--muted)}
.b .step dd{margin:0;font-weight:600}
.b .pl{border:1px solid var(--border);border-radius:var(--r);padding:12px;margin-bottom:10px}
.b .pl .top{display:flex;gap:8px;align-items:flex-start}
.b .pl .top b{flex:1;line-height:1.3}
.b .pl .top small{display:block;font-weight:400;color:var(--muted);font-size:15px}
.b .pl .facts{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 10px}
.b .pl .two{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.b .pl label{display:block;font-weight:700;font-size:15px;margin-bottom:3px}
.b .pl input{width:100%;height:48px;border:2px solid var(--ink);border-radius:var(--r);padding:0 10px;font:inherit;font-size:18px;text-align:right;background:#fff;font-variant-numeric:tabular-nums}
.b .pl .res{display:flex;justify-content:space-between;margin-top:10px;padding-top:8px;border-top:1px dashed var(--border);font-size:16px}
.b .pl .res b{font-variant-numeric:tabular-nums}
.b .addbtn{width:100%;border-style:dashed}
.b .sumtab{width:100%;border-collapse:collapse;font-size:16px;font-variant-numeric:tabular-nums}
.b .sumtab td{padding:6px 0}
.b .sumtab td:last-child{text-align:right}
.b .sumtab .gt td{border-top:2px solid var(--ink);font-weight:700;font-size:19px;padding-top:10px}
.b .note{font-size:15px;color:var(--muted);margin:8px 0 0}
.b .sticky{position:sticky;bottom:0;background:var(--surface);border-top:2px solid var(--ink);padding:10px 12px;z-index:2}
.b .sticky .sum{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px}
.b .sticky .sum b{font-size:22px;font-variant-numeric:tabular-nums}
.b .sticky .btns{display:grid;grid-template-columns:1fr 1.5fr;gap:8px}
"""


def b_mobile_nav(lang, cur):
    t = T[lang]
    keys = ["home", "stock", "orders", "tasks", "more"]
    return '<nav class="m-bottom" aria-label="Main">' + "".join(
        f'<a href="#"{" aria-current=page" if k == cur else ""}>{ic(k)}<span>{t["nav"][i]}</span></a>' for i, k in enumerate(keys)
    ) + "</nav>"


def b_home(lang):
    t = T[lang]
    ppl = PEOPLE[lang]
    att = [(t["low"], 4, True), (t["overdue"], 3, True), (t["late"], 1, True), (t["approve"], 2, False)]
    att_html = "".join(
        f'<li><a href="#"><span class="big num{" bad" if bad else ""}">{n}</span><span class="t">{l}<small>{t["see"]}</small></span>{ic("right", "ic chev")}</a></li>'
        for l, n, bad in att
    )
    qa = "".join(f'<a href="#">{ic(k)}{l}</a>' for k, l in zip(["in", "out", "receive"], t["q"]))
    exp = (
        f'<div class="r">{ic("truck")}<div class="main"><b>Navkar Cement Agency</b><small>PO/2026-27/0145 · 120 {t["bags"]}</small></div><span class="tag plain">{t["due_tag"]}</span></div>'
        f'<div class="r">{ic("truck")}<div class="main"><b>Sardar Pipe Depot</b><small>PO/2026-27/0139 · 4 {t["items"]}</small></div><span class="tag late">{ic("alert")}{t["late_sub"]}</span></div>'
    )
    who = "".join(
        f'<div class="r who"><b>{p}</b><span class="dots" aria-label="{t["done_of"].format(d=d, t=n)}">{"".join("<i class=f></i>" if k < d else "<i></i>" for k in range(n))}</span><small class="muted">{t["done_of"].format(d=d, t=n)}</small></div>'
        for p, (d, n) in zip(ppl, TASKS)
    )
    return f"""<div class="b m" lang="{lang}">
<header class="m-top"><div><b>{BIZ}</b><small>{CITY}</small></div><button class="icon-btn" aria-label="Notifications">{ic("bell")}<span class="badge">3</span></button></header>
<main class="m-main">
<div class="hello"><h1>{t["today"]}</h1><p>{t["date"]}</p></div>
<section class="sec"><h2>{t["attention"]}</h2><ul class="alist">{att_html}</ul></section>
<section class="sec"><h2>{t["quick"]}</h2><div class="qa">{qa}</div></section>
<section class="sec"><h2>{t["expected"]}</h2><div class="panel">{exp}</div></section>
<section class="sec"><h2>{t["tasks_today"]}</h2><div class="panel">{who}</div></section>
</main>{b_mobile_nav(lang, "home")}</div>"""


def b_items():
    rows = []
    for code, nm, loc, cat, unit, q, r, cost in ITEMS:
        if not (D(q) < D(r)):
            continue
        val = (D(q) * D(cost)).quantize(D("0.01"))
        tag = stock_tag(q, r)
        rows.append(
            f'<tr><td class="it"><a href="#">{nm}</a><small lang="gu">{loc} · {code}</small></td><td>{cat}</td>'
            f'<td class="r"><div class="st"><span>{qty(q, unit)}</span>{tag}</div></td><td class="r">{qty(r, unit)}</td><td class="r">{inr(val)}</td>'
            f'<td><a href="#">Order more</a></td></tr>'
        )
    return f"""<div class="b d" lang="en">
<header class="hdr"><b>{BIZ}</b><nav aria-label="Main"><a href="#">{ic("home")}Home</a><a href="#" aria-current="true">{ic("stock")}Stock</a><a href="#">{ic("orders")}Purchases</a><a href="#">{ic("tasks")}Tasks</a><a href="#">{ic("chart")}Reports</a><a href="#">{ic("users")}Team</a><a href="#">{ic("settings")}Settings</a></nav>
<div class="right"><div class="s">{ic("search")}Search everything</div><span>{ic("bell")}</span><span>Ramesh</span></div></header>
<div class="subnav"><a href="#" aria-current="page">Items</a><a href="#">Stock in / out</a><a href="#">Count</a><a href="#">Transfers</a></div>
<div class="wrap">
<div class="phead"><div><h1>Items</h1><p>Everything you keep in stock, how much you have, and what it is worth.</p></div><div class="acts"><a href="#" class="more">Import or export ▾</a><a href="#" class="btn primary">{ic("plus")}Add an item</a></div></div>
<aside class="fpanel"><h2>Filter</h2>
<span class="lbl">Search</span><p class="hint">Name, Gujarati name or code</p><input class="tin" value=""><br>
<fieldset><legend>Stock</legend><label><input type="radio" name="s"> All items</label><label><input type="radio" name="s" checked> Low or out of stock</label><label><input type="radio" name="s"> Out of stock only</label></fieldset>
<fieldset><legend>Category</legend><label><input type="checkbox"> Cement</label><label><input type="checkbox"> Hardware</label><label><input type="checkbox"> Paint</label><label><input type="checkbox"> Plumbing</label><label><input type="checkbox"> Tools</label></fieldset>
<fieldset><legend>Location</legend><label><input type="checkbox" checked> Shop</label><label><input type="checkbox" checked> Main godown</label></fieldset>
<button class="btn" style="width:100%">Apply filters</button></aside>
<div><div class="chips"><b>4 items</b> match: <span class="chip">Low or out of stock {ic("x")}</span><a href="#">Clear filters</a></div>
<table class="t"><thead><tr><th>Item</th><th>Category</th><th class="r">In stock</th><th class="r">Reorder at</th><th class="r">Stock value</th><th></th></tr></thead><tbody>{"".join(rows)}</tbody></table>
<div class="pager"><span class="muted">Showing all 4</span><a href="#">{ic("download")} Download this list (Excel)</a></div></div>
</div></div>"""


def b_po():
    rows, sub, cg, sg, gt = po_math()
    lines = ""
    for (nm, loc, stock, last, when, q, unit, rate, g), amt, tax in rows:
        st = '<span class="tag out">' + ic("x") + "Out of stock</span>" if stock.startswith("0") else (
            f'<span class="tag low">{ic("alert")}Only {stock} left</span>' if stock.startswith("14") else f'<span class="tag plain">{stock} in stock</span>')
        lines += f"""<div class="pl"><div class="top"><b>{nm}<small lang="gu">{loc}</small></b><button class="icon-btn" style="width:40px;height:40px;margin:-8px -8px 0 0;color:var(--ink-2)" aria-label="Remove {nm}">{ic("trash")}</button></div>
<div class="facts">{st}<span class="tag plain">Last rate {inr(last)}</span></div>
<div class="two"><div><label>Quantity ({unit})</label><input inputmode="decimal" value="{q}"></div><div><label>Rate (₹ per {unit})</label><input inputmode="decimal" value="{rate}"></div></div>
<div class="res"><span class="muted">+ GST {g}%: {inr(tax)}</span><b>{inr(amt)}</b></div></div>"""
    return f"""<div class="b m" lang="en">
<header class="m-head"><button class="icon-btn" aria-label="Back">{ic("left")}</button><h1>New purchase order</h1><span class="tag plain">Draft</span></header>
<main class="m-main" style="padding-top:14px">
<section class="step"><h2><span class="n done">✓</span>Supplier<a href="#">Change</a></h2><div class="body"><dl><dt>Name</dt><dd>Sardar Pipe Depot</dd><dt>Place</dt><dd>Vadodara, Gujarat</dd><dt>Pays in</dt><dd>30 days</dd></dl></div></section>
<section class="step"><h2><span class="n">2</span>What do you want to order?</h2><div class="body">{lines}
<button class="btn addbtn">{ic("plus")}Add another item</button></div></section>
<section class="step"><h2><span class="n">3</span>Delivery</h2><div class="body"><dl><dt>Deliver to</dt><dd>Main godown, Anand</dd><dt>Expected by</dt><dd>Wed, 23 Dec 2026</dd></dl><p class="note"><a href="#">Change delivery details</a></p></div></section>
<section class="step"><h2><span class="n">4</span>Check the total</h2><div class="body"><table class="sumtab"><tr><td>Items (3)</td><td>{inr(sub)}</td></tr><tr><td>CGST 9%</td><td>{inr(cg)}</td></tr><tr><td>SGST 9%</td><td>{inr(sg)}</td></tr><tr class="gt"><td>Total</td><td>{inr(gt)}</td></tr></table>
<p class="note">Same state as you, so CGST + SGST applies. Tax shown is an estimate; the supplier's tax invoice is final.</p></div></section>
</main>
<div class="sticky"><div class="sum"><span>Total</span><b>{inr(gt)}</b></div><div class="btns"><button class="btn">Save draft</button><button class="btn primary">Send to supplier</button></div></div></div>"""


def page(title, intro, css, screens):
    frames = ""
    for group in screens:
        frames += '<div class="row">' + "".join(
            f'<div class="frame-wrap"><p class="cap">{cap}</p><div class="frame {kind}">{html}</div></div>' for cap, kind, html in group
        ) + "</div>"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{FONTFACE}{CANVAS_CSS}{css}</style></head>
<body class="canvas">{sprite()}<div class="canvas-head">{intro}</div>{frames}</body></html>"""


INTRO_A = """<h1>Direction A — “Khata”: the register, made calm</h1>
<p>Warm paper surface, ruled rows, totals closed with a double rule like a bound register. Dense on desktop (Tally-like: <kbd>/</kbd> to search, <kbd>N</kbd> for new), compact on mobile. Left sidebar with sub-pages on desktop. 16 px base type. Static mockup: nothing is clickable. Gujarati and Hindi strings are <b>drafts</b> for native-speaker review. Font: the <b>Anek</b> family (Latin, Devanagari, Gujarati), per DECISIONS D-022.</p>
<p><a href="../index.html">All directions</a> · <a href="../b-counter/index.html">Direction B</a></p>"""
INTRO_B = """<h1>Direction B — “Counter”: big, clear, one question at a time</h1>
<p>Cool white surfaces, ink-blue header bar, larger 17 px type and 48 px controls, strong yellow focus ring (GOV.UK-style). Filters in a side panel; the order form is broken into numbered steps ending with “Check the total”. Top navigation on desktop. Static mockup: nothing is clickable. Gujarati and Hindi strings are <b>drafts</b> for native-speaker review. Font: the <b>Anek</b> family (Latin, Devanagari, Gujarati), per DECISIONS D-022.</p>
<p><a href="../index.html">All directions</a> · <a href="../a-khata/index.html">Direction A</a></p>"""

(OUT / "a-khata").mkdir(parents=True, exist_ok=True)
(OUT / "b-counter").mkdir(parents=True, exist_ok=True)
(OUT / "a-khata" / "index.html").write_text(page("Direction A — Khata", INTRO_A, CSS_A, [
    [("Home · mobile 360 · English", "mobile", a_home("en")), ("Home · ગુજરાતી (draft)", "mobile", a_home("gu")), ("Home · हिन्दी (draft)", "mobile", a_home("hi"))],
    [("New purchase order · mobile 360", "mobile", a_po())],
    [("Items list · desktop 1280", "desktop", a_items())],
]), encoding="utf-8")
(OUT / "b-counter" / "index.html").write_text(page("Direction B — Counter", INTRO_B, CSS_B, [
    [("Home · mobile 360 · English", "mobile", b_home("en")), ("Home · ગુજરાતી (draft)", "mobile", b_home("gu")), ("Home · हिन्दी (draft)", "mobile", b_home("hi"))],
    [("New purchase order · mobile 360", "mobile", b_po())],
    [("Items list · desktop 1280 (filtered to low stock)", "desktop", b_items())],
]), encoding="utf-8")
print("ok")
