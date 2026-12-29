from pathlib import Path
import os
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib.font_manager import FontProperties
from PIL import Image as PILImage
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, PageBreak,
    Image, Table, TableStyle, XPreformatted, KeepTogether,
)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "NetGuardian-Technical-Documentation.pdf"
IMAGES = ROOT / "docs" / "images" / "technical"
IMAGES.mkdir(parents=True, exist_ok=True)
PAGE_W, PAGE_H = A4
COMMIT = "fa8a3c7cf7c0a97c8b754f85bb77cc6fe092fbbd"

NAVY = HexColor("#16324A")
BLUE = HexColor("#176B87")
TEAL = HexColor("#168475")
CYAN = HexColor("#DFF3F4")
PALE = HexColor("#F1F6F8")
PALE_BLUE = HexColor("#E8F1F7")
AMBER = HexColor("#A65D03")
PALE_AMBER = HexColor("#FFF5E3")
RED = HexColor("#A13D3D")
PALE_RED = HexColor("#FCEEEE")
BODY = HexColor("#26343D")
MUTED = HexColor("#60717C")
RULE = HexColor("#AFC0C9")
WHITE = HexColor("#FFFFFF")

regular = os.environ.get("DAIMON_CJK_FONT_REGULAR")
bold = os.environ.get("DAIMON_CJK_FONT_BOLD")
if not regular or not bold:
    raise RuntimeError("Не найдены управляемые шрифты Daimon")
pdfmetrics.registerFont(TTFont("Tech", regular))
pdfmetrics.registerFont(TTFont("Tech-Bold", bold))
pdfmetrics.registerFontFamily("Tech", normal="Tech", bold="Tech-Bold", italic="Tech", boldItalic="Tech-Bold")
FP = FontProperties(fname=regular)
FP_BOLD = FontProperties(fname=bold)

# ---------- Схемы ----------

def canvas(figsize=(12, 6), ylim=60):
    fig, ax = plt.subplots(figsize=figsize)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, ylim)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fc="#F1F6F8", ec="#176B87", size=10, bold_text=False, radius=1.4):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f"round,pad=0.45,rounding_size={radius}",
        linewidth=1.35, edgecolor=ec, facecolor=fc,
    )
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontproperties=FP_BOLD if bold_text else FP, fontsize=size,
            color="#26343D", linespacing=1.35)
    return patch


def arrow(ax, x1, y1, x2, y2, text=None, color="#176B87", style="-|>", rad=0.0, size=8.5):
    patch = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style,
                            mutation_scale=13, linewidth=1.25, color=color,
                            connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(patch)
    if text:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 1.2, text,
                ha="center", va="bottom", fontproperties=FP, fontsize=size,
                color=color, bbox=dict(facecolor="white", edgecolor="none", pad=1.2))


def label(ax, x, y, text, size=9, color="#60717C", bold_text=False, ha="center"):
    ax.text(x, y, text, ha=ha, va="center", fontproperties=FP_BOLD if bold_text else FP,
            fontsize=size, color=color, linespacing=1.35)


def save(fig, name):
    path = IMAGES / name
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.12, facecolor="white")
    plt.close(fig)
    return path


def make_diagrams():
    # 1. Архитектура workspace
    fig, ax = canvas((12, 6.5), 66)
    box(ax, 5, 48, 25, 12, "UI\nHTML · CSS · JavaScript", "#E8F1F7", bold_text=True)
    box(ax, 38, 45, 29, 18, "NetGuardian.exe\nTauri 2 · AppState\nкоманды · вотчер · WFP\nдиагностика Claude", "#DFF3F4", bold_text=True)
    box(ax, 74, 48, 21, 12, "Windows\nпроцессы · SCM\nIFEO · WFP · IpHelper", "#FFF5E3", "#A65D03")
    box(ax, 18, 20, 29, 14, "netguardian-core\nconfig · vpn · ifeo\ntraffic · sites · ip_info", "#F1F6F8", bold_text=True)
    box(ax, 58, 20, 27, 14, "native-host.exe\nNative Messaging\nобщий config и VPN", "#F1F6F8")
    box(ax, 5, 2, 25, 10, "%APPDATA%\\NetGuardian\nJSON · журнал · снимки", "#FFFFFF")
    box(ax, 68, 2, 27, 10, "Браузерное расширение\nв разработке", "#FCEEEE", "#A13D3D")
    arrow(ax, 30, 54, 38, 54, "invoke / events")
    arrow(ax, 67, 54, 74, 54, "Win32 API")
    arrow(ax, 47, 45, 38, 34, "общий крейт")
    arrow(ax, 66, 34, 58, 45, "общий крейт", rad=-0.1)
    arrow(ax, 28, 20, 22, 12)
    arrow(ax, 71, 20, 78, 12, style="<->")
    label(ax, 50, 64, "Три crate в одном Rust workspace; защита исполняется в основном процессе", 10, "#16324A", True)
    save(fig, "01-architecture.png")

    # 2. Цикл вотчера и решение VPN
    fig, ax = canvas((12, 6.7), 68)
    box(ax, 3, 49, 19, 11, "Тик вотчера\n1 раз в секунду", "#E8F1F7", bold_text=True)
    box(ax, 28, 49, 22, 11, "Проверка VPN\nне чаще, чем раз в 2 с", "#E8F1F7")
    box(ax, 57, 52, 18, 9, "Совпал адаптер?", "#F1F6F8")
    box(ax, 80, 52, 17, 9, "up → Connected\ndown → Disconnected", "#DFF3F4")
    box(ax, 57, 36, 18, 9, "Адаптера нет:\nпубличный IP", "#F1F6F8")
    box(ax, 80, 36, 17, 9, "ответ → Unknown\nошибка → Disconnected", "#FFF5E3", "#A65D03")
    box(ax, 5, 20, 25, 10, "Connected\nснять карантин\nразрешить работу", "#DFF3F4", "#168475")
    box(ax, 38, 20, 25, 10, "Не Connected\nWFP → службы → процессы\nIFEO активен", "#FCEEEE", "#A13D3D")
    box(ax, 70, 20, 25, 10, "Следующий цикл\nPID и дерево строятся заново", "#F1F6F8")
    arrow(ax, 22, 54.5, 28, 54.5)
    arrow(ax, 50, 54.5, 57, 56)
    arrow(ax, 75, 56.5, 80, 56.5, "да / нет")
    arrow(ax, 66, 52, 66, 45, "нет совпадения")
    arrow(ax, 75, 40.5, 80, 40.5)
    arrow(ax, 88, 52, 20, 30, "Connected", rad=0.12)
    arrow(ax, 88, 36, 51, 30, "иначе", rad=-0.08)
    arrow(ax, 30, 25, 70, 25)
    arrow(ax, 63, 25, 70, 25)
    arrow(ax, 82, 20, 13, 49, rad=-0.28)
    label(ax, 50, 65, "Unknown намеренно не считается безопасным состоянием", 11, "#16324A", True)
    save(fig, "02-watcher-vpn.png")

    # 3. IFEO
    fig, ax = canvas((12, 5.8), 58)
    box(ax, 3, 38, 23, 12, "Пользователь или служба\nзапускает app.exe", "#E8F1F7", bold_text=True)
    box(ax, 34, 38, 28, 12, "Windows IFEO\nDebugger = NetGuardian.exe\n--ifeo-stub", "#FFF5E3", "#A65D03")
    box(ax, 71, 38, 25, 12, "Стаб читает config\nи определяет VPN", "#F1F6F8")
    box(ax, 7, 12, 35, 13, "Connected\nDEBUG_PROCESS → запуск original.exe\nDebugActiveProcessStop → выход", "#DFF3F4", "#168475")
    box(ax, 58, 12, 35, 13, "Disconnected / Unknown\noriginal.exe не создаётся\nпоказывается block-notice", "#FCEEEE", "#A13D3D")
    arrow(ax, 26, 44, 34, 44)
    arrow(ax, 62, 44, 71, 44)
    arrow(ax, 78, 38, 35, 25, "VPN активен", rad=0.08)
    arrow(ax, 87, 38, 79, 25, "иначе")
    label(ax, 50, 54, "При активном VPN вотчер обычно снимает Debugger, сохраняя маркер", 10.5, "#16324A", True)
    label(ax, 50, 4, "DEBUG_PROCESS предотвращает рекурсивный повторный IFEO-перехват", 9)
    save(fig, "03-ifeo.png")

    # 4. WFP
    fig, ax = canvas((12, 6.6), 67)
    box(ax, 3, 48, 25, 12, "Разрешённые корни\nclaude.exe · cowork-svc.exe\nchrome-native-host.exe", "#E8F1F7", bold_text=True)
    box(ax, 36, 48, 25, 12, "Существующие пути\n+ обнаруженные .exe\n+ дедупликация", "#F1F6F8")
    box(ax, 70, 48, 27, 12, "FwpmGetAppIdFromFileName0\nодин AppId на каждый путь", "#F1F6F8")
    layers = [
        (3, 27, "CONNECT_V4\nисходящие IPv4"),
        (28, 27, "CONNECT_V6\nисходящие IPv6"),
        (53, 27, "RECV_ACCEPT_V4\nвходящие IPv4"),
        (78, 27, "RECV_ACCEPT_V6\nвходящие IPv6"),
    ]
    for x, y, text in layers:
        box(ax, x, y, 19, 11, text, "#DFF3F4", "#168475", 9)
    box(ax, 15, 7, 31, 10, "Одна WFP-транзакция\nудалить старые → добавить новые\ncommit или abort", "#FFF5E3", "#A65D03")
    box(ax, 56, 7, 31, 10, "FWPM_SESSION_FLAG_DYNAMIC\nDrop / Close → фильтры исчезают\nдаже после сбоя процесса", "#F1F6F8")
    arrow(ax, 28, 54, 36, 54)
    arrow(ax, 61, 54, 70, 54)
    for x, _, _ in layers:
        arrow(ax, 83, 48, x + 9.5, 38, rad=0.0)
    arrow(ax, 50, 27, 32, 17)
    arrow(ax, 50, 27, 70, 17)
    label(ax, 50, 64, "На каждый собственный .exe создаются четыре BLOCK-фильтра ALE", 10.5, "#16324A", True)
    label(ax, 50, 2, "Общие node.exe / python.exe / cmd.exe и сетевой стек WSL/HCS в этот набор не входят", 9, "#A13D3D")
    save(fig, "04-wfp.png")

    # 5. Профиль Claude
    fig, ax = canvas((12, 6.2), 63)
    box(ax, 35, 48, 30, 10, "Известные корни профиля\nточное нормализованное имя", "#E8F1F7", bold_text=True)
    box(ax, 4, 29, 25, 11, "claude.exe\nкорень + дерево Electron", "#DFF3F4", "#168475")
    box(ax, 37.5, 29, 25, 11, "cowork-svc.exe\nпроцесс + SCM\nCoworkVMService", "#DFF3F4", "#168475")
    box(ax, 71, 29, 25, 11, "chrome-native-host.exe\nтолько если наблюдается\nи выбран в профиле", "#F1F6F8")
    box(ax, 8, 9, 34, 10, "Потомки\nnode / python / cmd / другие\nзавершаются только внутри дерева", "#FFF5E3", "#A65D03")
    box(ax, 57, 9, 34, 10, "Исключения\nNetGuardian и его дерево\nсистемные процессы · браузеры", "#FCEEEE", "#A13D3D")
    arrow(ax, 43, 48, 19, 40)
    arrow(ax, 50, 48, 50, 40)
    arrow(ax, 57, 48, 83, 40)
    arrow(ax, 17, 29, 22, 19)
    arrow(ax, 50, 29, 31, 19)
    label(ax, 50, 60, "PID не сохраняются: цели пересчитываются перед каждым действием", 10.5, "#16324A", True)
    label(ax, 50, 3, "approved_helpers — метаданные UI, а не разрешение на глобальное завершение по имени", 9)
    save(fig, "05-claude-tree.png")

    # 6. Глубокий снимок
    fig, ax = canvas((12, 6.5), 66)
    box(ax, 3, 48, 20, 11, "T0\nscan_claude()\nкорни и дерево", "#E8F1F7", bold_text=True)
    box(ax, 29, 48, 42, 11, "15 секунд · PowerShell\nWin32_ProcessStartTrace через CIM\nдо 500 событий запуска", "#DFF3F4", "#168475", bold_text=True)
    box(ax, 77, 48, 20, 11, "T1\nслужбы · TCP · UDP\nscan_claude()", "#E8F1F7", bold_text=True)
    arrow(ax, 23, 53.5, 29, 53.5)
    arrow(ax, 71, 53.5, 77, 53.5)
    box(ax, 3, 25, 27, 13, "Подтверждено\nпуть внутри пакета Claude\nкорневой PID / путь\nизвестная служба", "#DFF3F4", "#168475")
    box(ax, 36.5, 25, 27, 13, "Вероятно\nродитель связан с Claude\nPID найден в дереве\nили журнале запусков", "#FFF5E3", "#A65D03")
    box(ax, 70, 25, 27, 13, "Отброшено\nнет связи с пакетом,\nдеревом или событием", "#FCEEEE", "#A13D3D")
    box(ax, 20, 5, 60, 10, "AdvancedSnapshot → атомарная запись JSON\nпоследний результат в памяти → событие в UI\nникаких изменений профиля, процессов или WFP", "#F1F6F8", bold_text=True)
    arrow(ax, 50, 48, 17, 38)
    arrow(ax, 50, 48, 50, 38)
    arrow(ax, 50, 48, 83, 38)
    arrow(ax, 17, 25, 38, 15)
    arrow(ax, 50, 25, 50, 15)
    label(ax, 50, 63, "Сначала наблюдение, затем фильтрация по доказательствам связи", 10.5, "#16324A", True)
    save(fig, "06-deep-snapshot.png")

    # 7. Данные
    fig, ax = canvas((12, 5.8), 58)
    box(ax, 3, 36, 25, 13, "config.json\nнастройки · приложения\nпрофиль · пути WFP", "#E8F1F7", bold_text=True)
    box(ax, 37.5, 36, 25, 13, "blocker.log\nVPN · IFEO · WFP\nзавершения · ошибки\nротация после 512 КиБ", "#F1F6F8")
    box(ax, 72, 36, 25, 13, "snapshots\\*.json\nручные и автоматические\nглубокие наблюдения", "#DFF3F4", "#168475")
    box(ax, 12, 10, 32, 12, "Только в памяти\nTrafficMonitor · SiteStatus\nlatest AdvancedSnapshot\nручные базовые снимки UI", "#FFF5E3", "#A65D03")
    box(ax, 57, 10, 31, 12, "Не собирается\nсодержимое консоли\nфайлы пользователя\nаргументы командной строки", "#FCEEEE", "#A13D3D")
    label(ax, 50, 54, "%APPDATA%\\NetGuardian — основной каталог релизной конфигурации", 10.5, "#16324A", True)
    arrow(ax, 28, 36, 28, 22, style="<->")
    arrow(ax, 50, 36, 40, 22, style="<->")
    arrow(ax, 84, 36, 76, 22, "экспорт требует проверки путей и IP")
    label(ax, 50, 3, "В debug-сборке каталог можно изолировать переменной NETGUARDIAN_CONFIG_DIR", 9)
    save(fig, "07-data.png")

# ---------- PDF ----------

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="TechBody", fontName="Tech", fontSize=9.6, leading=14.4, textColor=BODY, spaceAfter=7))
styles.add(ParagraphStyle(name="TechSmall", parent=styles["TechBody"], fontSize=8, leading=11.5, textColor=MUTED, spaceAfter=5))
styles.add(ParagraphStyle(name="TechH1", fontName="Tech-Bold", fontSize=18, leading=23, textColor=NAVY, spaceBefore=2, spaceAfter=11))
styles.add(ParagraphStyle(name="TechH2", fontName="Tech-Bold", fontSize=12.7, leading=17, textColor=BLUE, spaceBefore=11, spaceAfter=6))
styles.add(ParagraphStyle(name="TechH3", fontName="Tech-Bold", fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=8, spaceAfter=4))
styles.add(ParagraphStyle(name="TechBullet", parent=styles["TechBody"], leftIndent=14, firstLineIndent=-9, bulletIndent=3, spaceAfter=4))
styles.add(ParagraphStyle(name="TechCaption", fontName="Tech", fontSize=8, leading=11, textColor=MUTED, alignment=TA_CENTER, spaceBefore=4, spaceAfter=8))
styles.add(ParagraphStyle(name="TechSource", fontName="Tech", fontSize=7.5, leading=10.5, textColor=MUTED, leftIndent=5, spaceBefore=2, spaceAfter=7))
styles.add(ParagraphStyle(name="TechCode", fontName="Tech", fontSize=7.8, leading=10.5, textColor=NAVY, backColor=PALE, leftIndent=8, rightIndent=8, borderPadding=7, spaceBefore=5, spaceAfter=8))
styles.add(ParagraphStyle(name="CoverTitle", fontName="Tech-Bold", fontSize=29, leading=35, alignment=TA_CENTER, textColor=NAVY))
styles.add(ParagraphStyle(name="CoverSub", fontName="Tech", fontSize=12.5, leading=19, alignment=TA_CENTER, textColor=MUTED))
styles.add(ParagraphStyle(name="TOCTitle", fontName="Tech-Bold", fontSize=19, leading=24, textColor=NAVY, spaceAfter=14))
styles.add(ParagraphStyle(name="TableCell", fontName="Tech", fontSize=7.9, leading=11.2, textColor=BODY))
styles.add(ParagraphStyle(name="TableHead", fontName="Tech-Bold", fontSize=8, leading=11.2, textColor=NAVY))
styles.add(ParagraphStyle(name="NoteText", fontName="Tech", fontSize=9, leading=13.2, textColor=BODY))


def P(text, style="TechBody"):
    return Paragraph(text, styles[style])


def bullet(text):
    return Paragraph("• " + text, styles["TechBullet"])


def source(text):
    return P("Источник в коде: " + text, "TechSource")


def note(title, text, kind="info"):
    palette = {
        "info": (PALE_BLUE, BLUE),
        "ok": (CYAN, TEAL),
        "warn": (PALE_AMBER, AMBER),
        "danger": (PALE_RED, RED),
    }
    bg, accent = palette[kind]
    cell = P(f"<b>{title}</b><br/>{text}", "NoteText")
    t = Table([[cell]], colWidths=[16.55*cm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
        ("BOX", (0, 0), (-1, -1), 0.35, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return [Spacer(1, 4), t, Spacer(1, 9)]


def code(text):
    return [XPreformatted(escape(text.strip("\n")), styles["TechCode"])]


def table(headers, rows, widths, font_style="TableCell"):
    data = [[P(str(h), "TableHead") for h in headers]]
    data.extend([[P(str(cell), font_style) for cell in row] for row in rows])
    result = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), PALE_BLUE),
        ("LINEABOVE", (0, 0), (-1, 0), 1.1, NAVY),
        ("LINEBELOW", (0, 0), (-1, 0), 0.65, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 1.1, NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    for idx in range(1, len(data)):
        if idx % 2 == 0:
            commands.append(("BACKGROUND", (0, idx), (-1, idx), HexColor("#FAFCFD")))
    result.setStyle(TableStyle(commands))
    return result


def figure(filename, caption, width=16.5*cm, max_height=11.4*cm):
    path = IMAGES / filename
    with PILImage.open(path) as source_image:
        w, h = source_image.size
    height = width * h / w
    if height > max_height:
        width = max_height * w / h
        height = max_height
    image = Image(str(path), width=width, height=height, hAlign="CENTER")
    return [image, P(caption, "TechCaption")]


class TechDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and hasattr(flowable, "toc_level"):
            self.notify("TOCEntry", (flowable.toc_level, flowable.toc_text, self.page, flowable.bookmark))


heading_number = 0


def heading(text, level=0):
    global heading_number
    heading_number += 1
    key = f"technical-section-{heading_number}"
    style = "TechH1" if level == 0 else "TechH2" if level == 1 else "TechH3"
    paragraph = Paragraph(f'<a name="{key}"/>{text}', styles[style])
    paragraph.toc_level = level
    paragraph.toc_text = text
    paragraph.bookmark = key
    paragraph.keepWithNext = True
    return paragraph


def page(canvas_obj, doc):
    canvas_obj.saveState()
    canvas_obj.setTitle("NetGuardian 0.2.0 — техническая документация")
    canvas_obj.setAuthor("NetGuardian")
    canvas_obj.setSubject("Архитектура, алгоритмы блокировки, WFP, IFEO и диагностика Claude")
    if doc.page > 1:
        canvas_obj.setStrokeColor(RULE)
        canvas_obj.setLineWidth(0.4)
        canvas_obj.line(2.0*cm, PAGE_H-1.35*cm, PAGE_W-2.0*cm, PAGE_H-1.35*cm)
        canvas_obj.setFont("Tech", 7.6)
        canvas_obj.setFillColor(MUTED)
        canvas_obj.drawString(2.0*cm, PAGE_H-1.14*cm, "NetGuardian 0.2.0 · Техническая документация")
        canvas_obj.drawRightString(PAGE_W-2.0*cm, PAGE_H-1.14*cm, "fa8a3c7")
        canvas_obj.drawString(2.0*cm, 1.05*cm, "Windows 10/11 · Rust + Tauri 2")
        canvas_obj.drawRightString(PAGE_W-2.0*cm, 1.05*cm, f"Страница {doc.page}")
    canvas_obj.restoreState()


make_diagrams()
doc = TechDoc(
    str(OUT), pagesize=A4, leftMargin=2.0*cm, rightMargin=2.0*cm,
    topMargin=1.75*cm, bottomMargin=1.65*cm,
    title="NetGuardian 0.2.0 — техническая документация",
    author="NetGuardian", subject="Внутреннее устройство и алгоритмы защиты",
)
frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
doc.addPageTemplates([PageTemplate(id="technical", frames=[frame], onPage=page)])
story = []

# Обложка
story += [Spacer(1, 1.6*cm)]
logo = ROOT / "ui" / "img" / "logo.png"
if logo.exists():
    story += [Image(str(logo), width=2.5*cm, height=2.5*cm, hAlign="CENTER"), Spacer(1, 0.7*cm)]
story += [
    P("NetGuardian", "CoverTitle"),
    Spacer(1, 0.2*cm),
    P("Техническая документация", "CoverSub"),
    Spacer(1, 0.7*cm),
    P("Архитектура · алгоритмы · границы защиты<br/>процессы · IFEO · WFP · диагностика Claude", "CoverSub"),
    Spacer(1, 2.1*cm),
    table(["Параметр", "Значение"], [
        ["Версия", "0.2.0"],
        ["Платформа", "Windows 10/11, x64"],
        ["Основа документа", f"Исходный код, commit {COMMIT}"],
        ["Стек", "Rust workspace · Tauri 2 · WebView2 · Win32 API · PowerShell CIM"],
        ["Назначение", "Инженерный разбор внутреннего устройства, не руководство пользователя"],
    ], [4.0*cm, 12.55*cm]),
    Spacer(1, 0.65*cm),
    P("Документ описывает только наблюдаемую реализацию NetGuardian. Он не утверждает, что Claude или другой продукт собирает конкретные данные: предметом являются механизмы обнаружения, завершения и сетевого ограничения процессов на компьютере пользователя.", "TechSmall"),
    PageBreak(),
]

story += [P("Содержание", "TOCTitle")]
toc = TableOfContents()
toc.levelStyles = [
    ParagraphStyle(name="TechTOC0", fontName="Tech-Bold", fontSize=9, leading=12.6, leftIndent=0, firstLineIndent=0, textColor=NAVY),
    ParagraphStyle(name="TechTOC1", fontName="Tech", fontSize=8.1, leading=10.8, leftIndent=14, firstLineIndent=0, textColor=BODY),
    ParagraphStyle(name="TechTOC2", fontName="Tech", fontSize=7.7, leading=10.2, leftIndent=27, firstLineIndent=0, textColor=MUTED),
]
story += [toc, PageBreak()]

# 1
story += [heading("1. Назначение и модель защиты")]
story += [P("NetGuardian — локальный контроллер исполнения и сетевого доступа для Windows. Его основная задача — привязать работу выбранных приложений к состоянию VPN. Пока обнаружен активный виртуальный адаптер, приложение работает обычно. Во всех остальных состояниях NetGuardian может завершать процессы, запрещать новый запуск через IFEO и включать динамические WFP-фильтры.")]
story += [P("В версии 0.2.0 добавлен отдельный контур для Claude Desktop. Он сочетает индивидуальный профиль полного завершения, безопасную симуляцию, остановку <b>CoworkVMService</b> через Service Control Manager и read-only-наблюдение за короткоживущими процессами, службами и сетевыми конечными точками.")]
story += [heading("1.1. Три разных типа операций", 1)]
story += [table(["Контур", "Операции", "Меняет ли систему"], [
    ["Наблюдение", "Обычный и глубокий снимки Claude; чтение процессов, служб, HCS VM, TCP/UDP и событий запуска.", "Нет. Глубокий результат сохраняется в JSON, но не меняет профиль и правила."],
    ["Подготовка", "Сохранение профиля; включение простой блокировки, IFEO или WFP; запись путей .exe.", "Да: config.json, а для IFEO также HKLM."],
    ["Принуждение", "Завершение дерева процессов, остановка службы через SCM, установка BLOCK-фильтров.", "Да. Выполняется вотчером или явной командой полного завершения."],
], [3.0*cm, 8.5*cm, 5.05*cm])]
story += [Spacer(1, 8), P("Такое разделение принципиально: результат диагностики не становится правилом блокировки автоматически. Косвенно связанный процесс может быть показан как «вероятный», но это не разрешает NetGuardian глобально завершать все процессы с таким именем.")]
story += [heading("1.2. Независимые барьеры", 1)]
story += [bullet("<b>Простая блокировка</b> устраняет уже работающее дерево процессов. Это реактивный механизм: между запуском и следующим сканированием существует короткое окно.")]
story += [bullet("<b>IFEO</b> перехватывает попытку создать конкретный .exe и не даёт оригинальному процессу появиться при небезопасном состоянии VPN.")]
story += [bullet("<b>WFP</b> ограничивает новые сетевые подключения собственных исполняемых файлов. Он не заменяет завершение процессов и не доказывает отсутствие других сетевых путей.")]
story += [bullet("<b>Профиль Claude</b> расширяет простой вотчер: добавляет известные корни, потомков и штатную остановку независимой службы.")]
story += note("Принцип fail closed", "В защитных контурах безопасным считается только <b>VpnState::Connected</b>. <b>Unknown</b> обрабатывается как отсутствие подтверждённого VPN: вотчер включает ограничения, IFEO-стаб не запускает оригинал, native host возвращает connected = false.", "ok")
story += [heading("1.3. Что находится вне модели гарантии", 1)]
story += [P("NetGuardian не является EDR, песочницей или полноценным сетевым экраном для всей системы. Он не инспектирует содержимое консоли, не читает пользовательские документы ради диагностики и не строит поведенческую атрибуцию Claude. Документируемые ограничения включают VPN без виртуального адаптера, WSL/HCS, универсальных помощников, уже установленные соединения и состояние защиты после закрытия основного приложения.")]
story += [source("README.md:9–31; src-tauri/src/app_blocking.rs:1–17; src-tauri/src/claude_guard.rs:1–6.")]

# 2
story += [heading("2. Архитектура Rust workspace")]
story += figure("01-architecture.png", "Рисунок 1. Границы модулей, общих данных и операционной системы.")
story += [P("Корневой <b>Cargo.toml</b> объединяет три crate: <b>core</b>, <b>src-tauri</b> и <b>native-host</b>. В release-профиле включены LTO, один codegen unit, оптимизация размера, strip и <b>panic = \"abort\"</b>. Это уменьшает бинарный файл, но означает, что panic в release не разматывает стек: процесс завершается аварийно.")]
story += [table(["Компонент", "Ответственность", "Ключевые зависимости"], [
    ["netguardian-core", "Конфигурация, VPN, IFEO, трафик, сайты, внешний IP, автозапуск и elevation. Не содержит Tauri.", "sysinfo, reqwest, windows, winreg, directories"],
    ["netguardian / src-tauri", "GUI-процесс, команды Tauri, AppState, вотчер, завершение процессов, WFP и оба уровня диагностики Claude.", "tauri 2, tokio, sysinfo, windows"],
    ["native-host", "Отдельный процесс Native Messaging для расширения браузера. Использует общий config и алгоритм VPN.", "tokio, serde_json, netguardian-core"],
    ["ui", "Статические HTML/CSS/JS без frontend-сборщика. Обращается к Rust через глобальный Tauri IPC.", "WebView2, withGlobalTauri"],
], [3.3*cm, 8.7*cm, 4.55*cm])]
story += [heading("2.1. Граница основного исполняемого файла", 1)]
story += [P("Точка входа <b>src-tauri/src/main.rs</b> сначала проверяет специальный режим <b>--ifeo-stub</b>. Обычный запуск создаёт <b>AppState</b>, регистрирует плагины shell, notification и single-instance, затем в <b>setup()</b> запускает два долгоживущих async-задания: <b>run_watcher</b> и <b>advanced_guard::run_monitor</b>. Команды UI регистрируются одним <b>invoke_handler</b>.")]
story += [P("Плагин single-instance при повторном запуске показывает и фокусирует существующее главное окно. WFP-контроллер не является глобальным singleton: он создаётся внутри единственного вотчера, поэтому обращения к engine handle сериализованы самим циклом.")]
story += [source("Cargo.toml:1–38; src-tauri/src/main.rs:489–575; core/src/lib.rs:1–14.")]

# 3
story += [heading("3. UI, Tauri IPC и конкурентность")]
story += [heading("3.1. Поток команд", 1)]
story += [P("Фронтенд вызывает Rust-команды через <b>invoke(...)</b>. Сериализация выполняется через Serde: структуры AppConfig, VpnStatus, DiagnosticSnapshot и AdvancedSnapshot превращаются в JSON-совместимые значения. Результаты автоматической диагностики дополнительно приходят событиями <b>claude-advanced-started</b>, <b>claude-advanced-snapshot</b> и <b>claude-advanced-error</b>.")]
story += code("UI invoke(command, payload)\n  → Tauri IPC\n    → Rust command(State<AppState>, ...)\n      → короткая работа с Mutex / async Mutex\n        → файловая операция, Win32 API или spawn_blocking\n          → Result / Serialize → UI")
story += [heading("3.2. AppState и выбор примитивов синхронизации", 1)]
story += [table(["Поле", "Тип", "Причина"], [
    ["config", "std::sync::Mutex&lt;AppConfig&gt;", "Короткие синхронные чтения и обновления. Вотчер клонирует нужные поля и не держит lock во время await."],
    ["traffic", "std::sync::Mutex&lt;TrafficMonitor&gt;", "Секундный sample и чтение серий выполняются синхронно."],
    ["sites", "tokio::sync::Mutex&lt;SiteMonitor&gt;", "Команды сайтов асинхронные; сетевые запросы вынесены за пределы lock."],
    ["advanced.capture_lock", "tokio::sync::Mutex&lt;()&gt;", "Только один 15-секундный PowerShell-наблюдатель одновременно."],
    ["advanced.latest", "std::sync::Mutex&lt;Option&lt;AdvancedSnapshot&gt;&gt;", "Последний полный результат клонируется в UI по команде."],
], [3.6*cm, 5.2*cm, 7.75*cm])]
story += [P("Глубокая диагностика блокирующая: Win32/CIM и ожидание PowerShell выполняются в <b>tauri::async_runtime::spawn_blocking</b>. Благодаря этому 15-секундное наблюдение не занимает async-worker и не останавливает вотчер. Автоматический запуск использует <b>try_lock</b> и пропускается при занятости; ручной запуск ожидает освобождения lock.")]
story += [heading("3.3. Таймеры, которые принадлежат UI", 1)]
story += [P("Не все периодические задачи являются фоновыми Rust-потоками. JavaScript запускает <b>trafficTick</b> каждую секунду, обновление VPN каждые 3 секунды и <b>sites_tick</b> каждые 20 секунд. SiteMonitor сам решает, какие адреса действительно созрели для пятиминутной проверки. Поэтому статистика трафика и проверки сайтов зависят от работающего WebView, в отличие от вотчера и планировщика снимков.")]
story += [heading("3.4. WebView и CSP", 1)]
story += [P("Tauri использует локальный frontendDist <b>../ui</b> и <b>withGlobalTauri = true</b>. CSP разрешает self, inline-стили, IPC и data:-изображения; внешние script-src не объявлены. Установщик встраивает bootstrapper WebView2. Основной UI получает Mica, при ошибке — Acrylic; окно block-notice создаётся отдельно и не перехватывает фокус при обновлении.")]
story += [source("src-tauri/src/main.rs:28–35, 107–135, 504–573; src-tauri/src/advanced_guard.rs:689–793; ui/js/app.js:898–904; src-tauri/tauri.conf.json:6–31, 45–54.")]

# 4
story += [heading("4. Конфигурация и хранение данных")]
story += figure("07-data.png", "Рисунок 2. Постоянные и временные данные NetGuardian.")
story += [heading("4.1. Расположение и атомарная запись", 1)]
story += [P("В релизной конфигурации <b>config_dir()</b> возвращает <b>%APPDATA%\\NetGuardian</b>. В debug-сборке переменная <b>NETGUARDIAN_CONFIG_DIR</b> позволяет перенаправить все настройки, журнал и снимки в изолированный каталог. Это используется для чистых тестов без изменения личной конфигурации пользователя.")]
story += [P("При первом отсутствии config.json создаётся файл со значениями Default. Сохранение выполняется через временный <b>config.tmp</b> и последующий <b>rename</b>. Аналогичная схема применяется к каждому глубокому JSON-снимку. Если JSON конфигурации повреждён, он заменяется конфигурацией по умолчанию; при ошибке чтения возвращается Default без гарантированной перезаписи.")]
story += [heading("4.2. Совместимость со старыми конфигурациями", 1)]
story += [P("Новые поля помечены <b>#[serde(default)]</b> или имеют функцию значения по умолчанию. Старый BlockedApp без профиля получает <b>shutdown_profile = None</b>, <b>wfp_enabled = false</b> и пустой список путей. Для AppConfig без настроек автоматики включаются снимок при старте и период 15 минут, однако фактическое выполнение всё равно требует активной простой блокировки Claude с WFP.")]
story += [table(["Структура", "Основные поля"], [
    ["AppConfig", "run_on_startup, claude_snapshot_on_startup, claude_snapshot_interval_minutes, sites, blocked_apps, blocked_domains, window_geometry, vpn_detection_order, hints и exclude_hints."],
    ["BlockedApp", "exe_name, display_name, enabled, ifeo_enabled, shutdown_profile, wfp_enabled, executable_paths."],
    ["ShutdownProfile", "process_names, service_names, package_family, kill_descendants, approved_helpers."],
    ["AdvancedSnapshot", "captured_at, observation_seconds, initial_process_count, trigger, вложенный DiagnosticSnapshot, services, launch_events, connections, warnings."],
], [4.0*cm, 12.55*cm])]
story += [heading("4.3. Журнал вотчера", 1)]
story += [P("<b>blocker.log</b> содержит Unix timestamp, переходы VPN, изменения IFEO/WFP, попытки остановки служб и статистику завершений. Для новых запусков дополнительно записываются до 12 целей с именем, PID, путём, родителем и временем старта. После 512 КиБ файл переименовывается в <b>blocker.log.old</b>; старый backup может быть замещён следующей ротацией. Ошибки записи журнала намеренно не прерывают защитный цикл.")]
story += [source("core/src/config.rs:16–219; src-tauri/src/app_blocking.rs:45–65; src-tauri/src/advanced_guard.rs:547–687.")]

# 5
story += [heading("5. Определение VPN")]
story += figure("02-watcher-vpn.png", "Рисунок 3. Решение VPN и место проверки в цикле вотчера.")
story += [heading("5.1. Метод adapter", 1)]
story += [P("Windows API <b>GetAdaptersAddresses</b> вызывается с AF_UNSPEC и GAA_FLAG_INCLUDE_PREFIX. Буфер увеличивается при ERROR_BUFFER_OVERFLOW. Для каждого IP_ADAPTER_ADDRESSES_LH считываются FriendlyName, Description и OperStatus; активным считается IfOperStatusUp = 1.")]
story += [P("Поиск выполняется по подстрокам без учёта регистра в имени и описании. Сначала отбрасываются exclude_hints, затем проверяются обычные hints. Если совпало несколько адаптеров, выбирается первый up; если up нет — первый совпавший, и итоговый статус будет Disconnected.")]
story += [table(["Включённые подстроки", "Исключённые подстроки"], [[
    "wintun, wireguard, amneziawg, hiddify, sing-box, tun, tap",
    "teredo, isatap, 6to4, loopback, bluetooth",
]], [8.25*cm, 8.3*cm])]
story += [P("Порядок по умолчанию — <b>[adapter, public_ip]</b>. Если найден любой подходящий адаптер, функция возвращает решение сразу: даже down-адаптер не отправляет алгоритм на резервную проверку IP. Это делает состояние адаптера источником истины для распознанного VPN.")]
story += [heading("5.2. Метод public_ip и Unknown", 1)]
story += [P("Если адаптер не найден, вызывается тот же запрос внешнего IP, что и вкладка «Как меня видят». Успешный ответ означает лишь доступность сети и даёт <b>Unknown</b>, а не Connected. Ошибка даёт Disconnected. Комментарий о сравнении baseline IP описывает более ранний замысел, но текущая реализация baseline не хранит и IP-адреса не сравнивает.")]
story += note("Важное следствие", "Наличие интернета не доказывает наличие VPN. При неизвестном адаптере пользователь должен добавить уникальную подстроку в <b>vpn_adapter_hints</b>. Системный прокси без TUN/TAP/WireGuard-адаптера текущим алгоритмом не распознаётся.", "warn")
story += [heading("5.3. Периодичность и потребители", 1)]
story += [P("Вотчер пересчитывает VPN примерно раз в 2 секунды, хотя сканирует процессы каждую секунду. IFEO-стаб вызывает независимую проверку на каждом перехваченном запуске. UI делает это каждые 3 секунды для отображения, native host — по запросу Status. Все используют общий <b>detect_vpn_status</b>, но сетевые вызовы могут дать разный результат в разные моменты времени.")]
story += [source("core/src/vpn.rs:40–201; core/src/config.rs:109–157; src-tauri/src/app_blocking.rs:132–177; src-tauri/src/main.rs:452–462; native-host/src/main.rs:99–111.")]

# 6
story += [heading("6. Процесс-вотчер и завершение дерева")]
story += [heading("6.1. Основной цикл", 1)]
story += code("каждую 1 с:\n  скопировать blocked_apps и VPN-настройки под lock\n  если пора — обновить VPN, пути WFP и состояние IFEO\n  если VPN не Connected:\n    1. синхронизировать WFP\n    2. остановить независимые службы профилей через SCM\n    3. обновить процессы и построить parent → children\n    4. найти seeds по exe_name и process_names\n    5. собрать дерево без protected PID\n    6. завершить цели, кроме PID активных служб\n    7. записать журнал и при необходимости показать notice")
story += [P("WFP намеренно активируется <b>до</b> завершения процессов. Если WFP-транзакция не удалась, прежний набор фильтров остаётся, а вотчер продолжает работу как второй барьер. Службы останавливаются до прямого kill; их PID дополнительно исключаются из списка прямых целей, чтобы SCM не расценил kill как аварийный сбой и не запустил recovery.")]
story += [heading("6.2. Построение целей", 1)]
story += [P("Имя процесса нормализуется в lowercase и получает суффикс .exe при необходимости. Корнями становятся точные совпадения <b>exe_name</b> и всех <b>shutdown_profile.process_names</b>. Для каждого корня <b>collect_tree</b> выполняет обход по снимку parent→children. При <b>kill_descendants = false</b> остаются только корни.")]
story += [P("PID не хранятся между запусками профиля. Вотчер помнит лишь seeds предыдущего скана, чтобы отличить новый запуск от процесса, который не удалось завершить. Повторное использование PID Windows теоретически может влиять на эту эвристику уведомления, но не на сохранённые правила профиля.")]
story += [heading("6.3. Защищённые процессы", 1)]
story += [P("Из дерева исключаются сам NetGuardian, его предки, его потомки и процессы с критичными именами: System/Registry/smss/csrss/wininit/winlogon/services/lsass/svchost/explorer/dwm/fontdrvhost. Отдельно защищены Chrome, Edge, Firefox, Brave, Opera, Vivaldi и Arc: браузер может оказаться потомком Claude после открытия ссылки или авторизации, но завершать весь браузер недопустимо.")]
story += [heading("6.4. Уведомления и ошибки", 1)]
story += [P("Одно окно <b>block-notice</b> создаётся или обновляется через Tauri event. Для каждого приложения действует cooldown 15 секунд, но он ограничивает только уведомления, не завершения. Ошибка kill фиксируется один раз для живого stuck PID; типичная причина — более высокий уровень привилегий цели.")]
story += note("Временное окно", "Простая блокировка реактивна. Процесс может успеть появиться на экране или выполнить часть инициализации до ближайшего сканирования. Для запрета самого создания процесса нужен IFEO, а для сетевого барьера — WFP.", "warn")
story += [source("src-tauri/src/app_blocking.rs:32–38, 112–177, 233–305, 308–462; src-tauri/src/termination.rs:14–165, 306–315.")]

# 7
story += [heading("7. IFEO: перехват запуска")]
story += figure("03-ifeo.png", "Рисунок 4. Два пути IFEO-стаба в зависимости от состояния VPN.")
story += [heading("7.1. Запись в реестре", 1)]
story += code(r'''HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\
  Image File Execution Options\<app.exe>
    Debugger = "<полный путь>\NetGuardian.exe" --ifeo-stub
    NetGuardianManaged = "1"''')
story += [P("При запуске app.exe Windows подставляет NetGuardian как debugger. Аргументы стаба содержат полный путь исходного .exe и исходные аргументы. Запись расположена в HKLM, поэтому включение, отключение, suspend и resume требуют elevated-процесса. Маркер позволяет отличить собственную запускаемую запись при снятии защиты.")]
story += [heading("7.2. Suspend и resume", 1)]
story += [P("Когда VPN подключён, вотчер вызывает <b>suspend_guard</b>: удаляет только Debugger и оставляет ключ с NetGuardianManaged. Когда VPN перестаёт быть Connected, <b>resume_guard</b> восстанавливает Debugger на текущий current_exe. Это сделано для Electron/Chromium: принудительный перезапуск каждого дочернего процесса через debugger может нарушить наследование дескрипторов.")]
story += [P("Из этого следует эксплуатационное требование: для штатного переключения IFEO основной NetGuardian должен работать от администратора. Если основной процесс закрыт при активном Debugger, стаб всё равно способен сам проверить VPN. При Connected он запустит оригинал, при другом состоянии покажет предупреждение. Однако автоматического suspend/resume без основного процесса нет.")]
story += [heading("7.3. Обход рекурсии при разрешённом запуске", 1)]
story += [P("Если стаб видит Connected, он создаёт оригинал с <b>DEBUG_PROCESS</b>. В этой ветке Windows не применяет IFEO Debugger повторно. Затем вызываются <b>DebugSetProcessKillOnExit(false)</b> и <b>DebugActiveProcessStop(child.id)</b>: дочерний процесс не должен умереть при выходе стаба и продолжает выполнение без отладчика.")]
story += [heading("7.4. Безопасное удаление и ограничения", 1)]
story += [P("<b>disable_guard</b> удаляет значения только при NetGuardianManaged = 1. Пустой подраздел удаляется целиком; чужой Debugger не удаляется. При этом <b>enable_guard</b> перед записью не сохраняет и не проверяет существующий Debugger: включать режим поверх настроенной отладочной записи не следует. Автозапуск и IFEO содержат путь к текущему NetGuardian.exe, поэтому перенос или обновление расположения требует перенастройки.")]
story += note("Аварийное восстановление", "Если после сбоя остался нежелательный запрет, отключите «Надёжную» из elevated NetGuardian. В ручном сценарии удаляйте только значения конкретного приложения в его IFEO-подразделе, предварительно проверив NetGuardianManaged; не очищайте весь раздел IFEO.", "danger")
story += [source("core/src/ifeo.rs:28–160; src-tauri/src/main.rs:309–348, 400–487; src-tauri/src/app_blocking.rs:206–229.")]

# 8
story += [heading("8. WFP-карантин")]
story += figure("04-wfp.png", "Рисунок 5. Путь от списка .exe до четырёх фильтров и динамической сессии.", max_height=12.0*cm)
story += [heading("8.1. Какие пути разрешены", 1)]
story += [P("WFP работает не по имени процесса, а по <b>FwpmGetAppIdFromFileName0</b> для полного пути. <b>existing_paths</b> оставляет сохранённые пути только если файл существует, а его basename входит в exe_name или process_names. <b>discover_paths</b> добавляет абсолютные существующие пути запущенных процессов тех же разрешённых имён. Нормализация слешей и lowercase используется для дедупликации без учёта регистра.")]
story += [P("Устаревшие каталоги версий MSIX отбрасываются, потому что старый файл перестаёт существовать. Пути обновляются во время двухсекундной проверки VPN, пока приложение можно наблюдать запущенным. <b>approved_helpers</b> и произвольные потомки в WFP не попадают: общий node.exe может обслуживать множество не связанных программ.")]
story += [heading("8.2. Четыре ALE-фильтра на путь", 1)]
story += [table(["Layer", "Направление / семейство", "Условие и действие"], [
    ["FWPM_LAYER_ALE_AUTH_CONNECT_V4", "Исходящее подключение, IPv4", "FWPM_CONDITION_ALE_APP_ID == AppId → FWP_ACTION_BLOCK"],
    ["FWPM_LAYER_ALE_AUTH_CONNECT_V6", "Исходящее подключение, IPv6", "То же условие по AppId → BLOCK"],
    ["FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4", "Входящее принятие, IPv4", "То же условие по AppId → BLOCK"],
    ["FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6", "Входящее принятие, IPv6", "То же условие по AppId → BLOCK"],
], [5.3*cm, 4.4*cm, 6.85*cm])]
story += [P("Фильтры размещаются в FWPM_SUBLAYER_UNIVERSAL с весом <b>0x7FFF_FFFF_FFFF_FFFF</b>. Для каждого фильтра сохраняется возвращённый u64 ID. Если желаемый набор путей совпал с активным, повторная транзакция не выполняется.")]
story += [heading("8.3. Транзакционная замена", 1)]
story += code("sync(desired):\n  desired = dedup_paths(desired)\n  если desired пуст → clear() → закрыть engine\n  если engine открыт и paths не изменились → Ok(false)\n  open(dynamic session)\n  FwpmTransactionBegin0\n    удалить прежние IDs (NOT_FOUND допустим)\n    для каждого path × 4 layers: FwpmFilterAdd0\n  ошибка → FwpmTransactionAbort0 → прежний набор сохраняется\n  успех → FwpmTransactionCommit0 → заменить active_paths и active_filter_ids")
story += [P("Сессия создаётся с <b>FWPM_SESSION_FLAG_DYNAMIC</b> и txnWaitTimeoutInMSec = 5000. <b>clear()</b> закрывает engine, а Drop вызывает clear. Динамическая семантика WFP удаляет связанные фильтры при закрытии handle, включая завершение процесса NetGuardian. Поэтому WFP-карантин не является постоянным правилом брандмауэра и не переживает закрытие приложения.")]
story += note("Границы WFP", "Фильтры предназначены для новых ALE-операций и не заменяют завершение уже работающего процесса. Они не охватывают общих интерпретаторов, сторонние .exe и сетевой стек внутри WSL/HCS. Включённая настройка wfp_enabled сама по себе не доказывает, что в данный момент существуют активные фильтры.", "warn")
story += [source("src-tauri/src/wfp.rs:27–34, 44–110, 120–310; src-tauri/src/app_blocking.rs:178–272; src-tauri/src/main.rs:244–302.")]

# 9
story += [heading("9. Обнаружение Claude и индивидуальный профиль")]
story += figure("05-claude-tree.png", "Рисунок 6. Корни, потомки и защищённые исключения профиля Claude.")
story += [heading("9.1. Известные компоненты", 1)]
story += [P("Базовый диагностический BlockedApp содержит три разрешённых имени: <b>claude.exe</b>, <b>cowork-svc.exe</b> и <b>chrome-native-host.exe</b>, а также службу <b>CoworkVMService</b>. Сканирование использует общий <b>target_pids</b>: корни определяются по точному имени, потомки — по актуальному дереву. В ObservedProcess relation равен core для seeds и descendant для остальных целей.")]
story += [heading("9.2. MSIX-пакет без привязки к версии", 1)]
story += [P("<b>package_from_path</b> ищет компонент пути, начинающийся с <b>claude_</b>. Из <b>Claude_19.9903.1.0_x64__pzs8sxrjxfjjc</b> извлекаются версия 19.9903.1.0 и семейство <b>Claude_pzs8sxrjxfjjc</b>. Путь до каталога пакета становится install_location. Для обнаружения пакета достаточно пути любого видимого процесса Claude; конкретный диск, номер версии и publisher id не захардкожены.")]
story += code(r'''C:\Program Files\WindowsApps\
  Claude_19.9903.1.0_x64__pzs8sxrjxfjjc\
    app\Claude.exe

Из каталога пакета:
  version = 19.9903.1.0
  family  = Claude_pzs8sxrjxfjjc''')
story += [heading("9.3. Что входит в обычный DiagnosticSnapshot", 1)]
story += [bullet("Пакет: имя, версия, family и install_location, если пакет удалось извлечь из пути процесса.")]
story += [bullet("Процессы: имя, PID, parent PID, путь .exe, start_time и relation. Аргументы командной строки не запрашиваются.")]
story += [bullet("CoworkVMService: состояние и PID через OpenSCManagerW/OpenServiceW/QueryServiceStatusEx.")]
story += [bullet("HCS VM: до 100 непустых строк <b>%SystemRoot%\\System32\\hcsdiag.exe list</b>, если утилита существует; ошибка превращается в warning.")]
story += [P("Обычный снимок не останавливает процессы и не меняет WFP. Два таких снимка в UI являются историческими точками настройки: они не обновляются сами и не должны интерпретироваться как текущий список процессов спустя время.")]
story += [heading("9.4. Валидация сохраняемого профиля", 1)]
story += [P("Backend отбрасывает любые process_names вне трёх CORE_PROCESSES и требует наличие claude.exe. Единственная разрешённая служба — CoworkVMService. approved_helpers очищаются от CORE и нескольких критичных системных имён; дополнительная защита браузеров реализована при построении дерева. В конфигурации сохраняются устойчивые имена и package_family, но не текущие PID.")]
story += [P("При сохранении существующий Claude активируется, а его executable_paths объединяются с заново найденными путями CORE, для которых подтверждён пакет. Новый профиль создаётся с <b>wfp_enabled = false</b>: сетевая защита включается отдельным действием и требует администратора.")]
story += [source("src-tauri/src/claude_guard.rs:20–25, 85–101, 110–225, 228–244, 287–372; src-tauri/src/termination.rs:131–165.")]

# 10
story += [heading("10. Симуляция и полное завершение Claude")]
story += [heading("10.1. Общий план", 1)]
story += [P("И симуляция, и реальное завершение начинают с сохранённого Claude, у которого существует shutdown_profile. <b>plan_for</b> заново обновляет список процессов, вычисляет seeds/targets и читает службы профиля. ShutdownPlan содержит процессы, службы, warnings и <b>requires_admin</b>. Последнее является информационным признаком: симуляция сама ничего не останавливает.")]
story += [table(["Действие", "Чтение состояния", "Побочные эффекты"], [
    ["claude_diagnostic_snapshot", "Пакет, дерево, Cowork, HCS VM", "Нет; не сохраняет профиль"],
    ["claude_save_profile", "Пути CORE и существующий config", "Записывает профиль и пути; включает простую блокировку Claude"],
    ["claude_simulate_shutdown", "Текущие цели и службы", "Нет; requires_admin только сообщается"],
    ["claude_execute_shutdown", "Цели до действия и контрольный план после", "Завершает процессы, останавливает службы"],
], [4.6*cm, 6.1*cm, 5.85*cm])]
story += [heading("10.2. Порядок реального завершения", 1)]
story += [P("Если в профиле есть службы и NetGuardian не elevated, команда сразу возвращает ошибку. Это строже, чем фоновый вотчер: ручная операция не выполняется частично без возможности остановить CoworkVMService. Далее формируется список targets и PID активных служб.")]
story += code("1. refresh_processes + target_pids\n2. active_service_pids(profile.service_names)\n3. для targets в обратном порядке:\n     пропустить PID активной службы\n     process.kill()\n4. для каждой службы: stop_service(name)\n5. пауза 600 мс\n6. plan_for(app).processes → remaining\n7. вернуть stopped_services, terminated_processes, errors, remaining")
story += [P("Обратный порядок targets выбран потому, что collect_tree обычно ставит родителя раньше потомков: завершение в обратную сторону сначала убирает детей и уменьшает вероятность их повторного порождения. Клиентские процессы завершаются до остановки SCM, чтобы ещё живой Claude не вызвал повторный запуск CoworkVMService через именованный канал.")]
story += [heading("10.3. Остановка службы через SCM", 1)]
story += [P("<b>stop_service</b> открывает Service Control Manager и службу с SERVICE_QUERY_STATUS | SERVICE_STOP. Если службы нет (ошибка 1060), возвращается Ok(false). Если она не остановлена и не находится в STOP_PENDING, отправляется SERVICE_CONTROL_STOP. Затем состояние опрашивается каждые 100 мс до STOPPED, максимум 10 секунд.")]
story += [P("Тип автозапуска, recovery actions и другие параметры не изменяются. Прямой kill процесса активной службы специально исключён: SCM мог бы счесть его сбоем и запустить новый PID. В фоновом вотчере отсутствие прав администратора не прерывает остальную защиту: ошибка службы логируется, а процессы и WFP продолжают обрабатываться.")]
story += note("Контрольный результат", "Поле remaining важнее самого факта отправленных kill/stop. Оно строится повторным сканированием после паузы и показывает, какие связанные процессы остались. Однако это мгновенная проверка, а не долговременное доказательство отсутствия повторного запуска.", "info")
story += [source("src-tauri/src/claude_guard.rs:246–285, 374–436; src-tauri/src/termination.rs:174–315; src-tauri/src/app_blocking.rs:280–305, 409–421.")]

# 11
story += [heading("11. Глубокая диагностика Claude")]
story += figure("06-deep-snapshot.png", "Рисунок 7. Временная шкала наблюдения и классификация доказательств.")
story += [heading("11.1. Три фазы", 1)]
story += [P("Расширенный снимок выполняет <b>scan_claude()</b> до наблюдения, затем запускает скрытый Windows PowerShell и после его завершения повторяет обычный снимок. Длительность фиксирована: 15 секунд. PowerShell вызывается с -NoLogo, -NoProfile, -NonInteractive, -ExecutionPolicy Bypass и CREATE_NO_WINDOW. JSON читается из stdout; stderr попадает в ошибку при ненулевом коде завершения.")]
story += [P("Наблюдение не использует ETW напрямую. Подписка создаётся через <b>Register-CimIndicationEvent -ClassName Win32_ProcessStartTrace</b>. Цикл Wait-Event раз в секунду проверяет события, а finally снимает регистрацию и забирает оставшиеся. При недоступности CIM-подписки код просто ждёт 15 секунд и продолжает сбор остальных данных с warning.")]
story += [heading("11.2. События запуска", 1)]
story += [P("Для каждого Win32_ProcessStartTrace сохраняются ProcessName, ProcessID, ParentProcessID и UTC timestamp. Чтобы получить executable_path, обработчик сразу запрашивает Win32_Process по PID: если короткоживущий процесс уже завершился, путь будет null. Лимит — 500 событий на наблюдение. Содержимое консоли и командная строка не читаются.")]
story += [P("Сырые события сортируются по (observed_at, process_id). Rust выполняет повторные проходы по ещё не принятым событиям. Событие принимается, если его .exe принадлежит пакету Claude либо parent PID уже находится в known_pids или ранее принятых launch_pids. Повторные проходы восстанавливают цепочки «родитель → ребёнок → внук», даже если исходный родитель завершился до финального снимка.")]
story += [table(["Уровень", "Условие для LaunchEvent", "Текст доказательства"], [
    ["confirmed", "executable_path распознан как компонент пакета Claude", "Исполняемый файл принадлежит пакету Claude"],
    ["probable", "parent_process_id связан с before/after-деревом или принятым событием", "Родительский PID N связан с Claude"],
    ["не включается", "Нет ни пакетного пути, ни доказанного родителя", "Событие остаётся за пределами AdvancedSnapshot"],
], [3.1*cm, 7.4*cm, 6.05*cm])]
story += [heading("11.3. Службы и зависимости", 1)]
story += [P("PowerShell объединяет Win32_Service с Get-Service: RequiredServices и DependentServices сохраняются как имена. Из PathName регулярным выражением извлекается путь до .exe, без сохранения полной командной строки. В итоговый список попадает не каждая служба Windows, а только связанная по пакетному пути, пути корня, root PID, имени известной службы или PID из дерева/журнала.")]
story += [P("Подтверждёнными считаются package_path, observed_path, root_pid или known_service; related_pid без этих признаков даёт probable. Для подтверждённых и вероятных служб отдельно формируются множества PID, которые затем влияют на классификацию сетевых записей.")]
story += note("Глубина графа служб", "RequiredServices и DependentServices сохраняются для уже связанной службы, но сами по себе имена зависимостей <b>не вызывают рекурсивное включение</b> этих других служб. Это предотвращает чрезмерное расширение результата по общесистемным зависимостям.", "info")
story += [source("src-tauri/src/advanced_guard.rs:19–20, 149–319, 321–465.")]

# 12
story += [heading("12. Сетевые доказательства и итоговый AdvancedSnapshot")]
story += [heading("12.1. TCP и UDP", 1)]
story += [P("После 15-секундного окна PowerShell снимает <b>Get-NetTCPConnection</b> и <b>Get-NetUDPEndpoint</b>. Для TCP сохраняются state, локальный/удалённый адреса и порты, OwningProcess. Для UDP доступны локальный endpoint и OwningProcess; в итоговом JSON state = bound, remote_address пуст, remote_port = 0. Это снимок конечных точек на момент запроса, а не полный 15-секундный журнал каждого пакета.")]
story += [table(["Класс NetworkEvidence", "OwningProcess должен входить хотя бы в одно множество"], [
    ["confirmed", "confirmed_launch_pids (пакетный .exe), confirmed_service_pids или root_pids"],
    ["probable", "known_pids (дерево before/after), launch_pids или probable_service_pids"],
    ["отброшено", "PID не связан ни с одним из перечисленных множеств"],
], [4.1*cm, 12.45*cm])]
story += [P("Имя процесса восстанавливается из before/after-снимков, принятых launch events и связанных служб. Записи сортируются по PID, протоколу и локальному порту. IP-адреса и порты являются диагностическими персональными данными: перед публикацией JSON их следует проверить.")]
story += [heading("12.2. Состав результата", 1)]
story += [table(["Поле", "Смысл"], [
    ["captured_at", "Unix timestamp финального обычного снимка, а не начала наблюдения"],
    ["observation_seconds", "15"],
    ["initial_process_count", "Число процессов в before-снимке"],
    ["trigger", "manual, startup или schedule"],
    ["snapshot", "Полный финальный DiagnosticSnapshot: процессы, пакет, Cowork, HCS VM, warnings"],
    ["services", "Только связанные ServiceEvidence с relation и evidence"],
    ["launch_events", "Принятые события запуска, максимум 500"],
    ["connections", "Связанные TCP/UDP-записи финального опроса"],
    ["warnings", "Ошибки PowerShell-подсистем; ошибка архивации добавляется сюда позже"],
], [4.2*cm, 12.35*cm])]
story += [heading("12.3. Read-only означает именно read-only для защиты", 1)]
story += [P("Сама диагностика создаёт процесс PowerShell, CIM-подписку и затем JSON-файл. Поэтому «read-only» относится к наблюдаемой конфигурации защиты: она не завершает процессы, не останавливает службы, не меняет профиль Claude и не добавляет WFP-фильтры. Результат глубокого снимка не модифицирует executable_paths и approved_helpers.")]
story += note("Интерпретация", "Пустой список процессов не является универсальным доказательством отсутствия активности: короткоживущий процесс мог не породить событие при недоступной CIM-подписке, соединение могло закрыться до финального опроса, а внутренние процессы WSL/HCS видны Windows лишь ограниченно. Снимок — набор доказательств за окно наблюдения, не непрерывный аудит.", "warn")
story += [source("src-tauri/src/advanced_guard.rs:321–545; src-tauri/src/claude_guard.rs:197–225.")]

# 13
story += [heading("13. Автоматические снимки и история")]
story += [heading("13.1. Условия запуска", 1)]
story += [P("Планировщик <b>run_monitor</b> запускается один раз в setup. Раз в секунду он перечитывает on_startup, interval и <b>wfp_ready</b>. Последнее означает лишь наличие BlockedApp claude.exe с enabled = true и wfp_enabled = true. Проверка не вызывает WfpController и не подтверждает число фактических фильтров.")]
story += [table(["Параметр", "Допустимые значения / поведение"], [
    ["claude_snapshot_on_startup", "true по умолчанию. Один запуск trigger = startup, если wfp_ready"],
    ["claude_snapshot_interval_minutes", "0, 5, 15, 30, 60; 0 отключает период; Default = 15"],
    ["Недопустимое значение из файла", "Планировщик трактует его как 0; команда сохранения UI такие значения отклоняет"],
    ["Изменение периода или wfp_ready", "Начинается новый полный интервал, без немедленного нагоняющего запуска"],
    ["Занятый capture_lock", "Автоматический запуск пропускается, не ставится в очередь"],
], [5.1*cm, 11.45*cm])]
story += [P("После startup-снимка следующий срок отсчитывается заново. После schedule-снимка также назначается полный новый интервал, поэтому 15-секундное наблюдение не накапливает отставание. Изменение настроек применяется без перезапуска NetGuardian.")]
story += [heading("13.2. Ручные и автоматические наблюдения", 1)]
story += [P("Ручная команда использует await capture_lock и дождётся текущего наблюдения. Автоматическая ветка отправляет событие started, вызывает run_and_store в spawn_blocking и затем передаёт полный snapshot или error в WebView. Последний успешный результат сохраняется в advanced.latest. При ошибке записи JSON результат всё равно показывается, но warning сообщает, что архивация не удалась.")]
story += [heading("13.3. JSON-история", 1)]
story += code("%APPDATA%\\NetGuardian\\snapshots\\\n    claude-<captured_at>-manual.json\n    claude-<captured_at>-startup.json\n    claude-<captured_at>-schedule.json")
story += [P("Имя trigger санитизируется: не ASCII alphanumeric заменяются дефисом. Запись идёт через .tmp и rename. Backend history читает все .json, пропускает нечитаемые/невалидные файлы и сортирует записи по captured_at и имени в обратном порядке. UI отображает первые 20. Кнопка открытия папки вызывает explorer.exe с путём snapshots.")]
story += [P("Признак <b>has_activity</b> истинен, если есть процессы в финальном снимке, хотя бы одна running-служба, launch events или connections. Начальное initial_process_count в этот признак не входит. Поэтому история позволяет отличить «было 4 процесса до теста, 0 после» от сохранившейся активности.")]
story += [source("src-tauri/src/advanced_guard.rs:547–793; core/src/config.rs:16–24, 88–95; src-tauri/src/main.rs:176–189; ui/js/app.js:662–694.")]

# 14
story += [heading("14. Вспомогательные подсистемы")]
story += [heading("14.1. Трафик по интерфейсам", 1)]
story += [P("TrafficMonitor хранит sysinfo::Networks и независимое состояние каждого интерфейса. В sample вызывается refresh_list, чтобы подхватить VPN-адаптер, появившийся после запуска. Для recv/sent вычисляются saturating deltas; скорость — delta / фактический Instant dt. Внутри величины байты/с, format_bps переводит их в бит/с умножением на 8.")]
story += [bullet("realtime series: до 300 точек, при секундном UI-тике примерно 5 минут.")]
story += [bullet("hourly_log: deltas с Instant; суммируются только записи за последние 3600 секунд; ёмкость 86 400 точек.")]
story += [bullet("since_boot: технически разница между текущим счётчиком и baseline при первом наблюдении интерфейса этим экземпляром TrafficMonitor. Название поля не означает чтение полной истории ОС до запуска NetGuardian.")]
story += [bullet("total_physical_bytes_since_boot: сумма интерфейсов, имена которых не совпали с vpn_adapter_hints. Это эвристическое исключение виртуальных адаптеров, а не аппаратная классификация.")]
story += [P("Раздельный учёт решает проблему двойного подсчёта TUN: один поток виден на виртуальном и физическом адаптерах. История трафика не сохраняется на диск.")]
story += [heading("14.2. Мониторинг сайтов", 1)]
story += [P("SiteMonitor нормализует ввод без схемы в https://, отклоняет пустую строку и пробелы. Запрос GET выполняется reqwest с таймаутом 10 секунд. Проверки созревших сайтов параллельны, но ограничены Semaphore(8). HTTP &lt; 500 считается up, включая 4xx; 5xx и сетевые ошибки — down. Хранятся код, миллисекунды, timestamp, ошибка и до 200 точек истории.")]
story += [P("CHECK_INTERVAL равен 5 минутам. take_due сразу отмечает адрес проверенным, чтобы два вызова не запустили дубль. Конфигурация хранит URL, а история и статус — только в памяти. UI вызывает tick каждые 20 секунд, поэтому фактический фоновый запрос выполняется не чаще внутреннего интервала.")]
story += [heading("14.3. Внешний IP", 1)]
story += [P("get_public_ip_info отправляет HTTP-запрос к ip-api.com с таймаутом 6 секунд и получает IP, страну, регион, город, ISP, организацию, ASN и timezone. Несмотря на комментарий о резервном HTTPS-зеркале, в текущей функции реализован один HTTP endpoint. Это внешняя передача запроса сервису и потенциально незашифрованный канал; функция не является анонимным измерением.")]
story += [heading("14.4. Автозапуск и native host", 1)]
story += [P("Автозапуск записывает путь текущего .exe в <b>HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\NetGuardian</b>. Повышение прав не требуется. Native host читает stdin/stdout по протоколу 4-byte little-endian length + UTF-8 JSON, ограничивает сообщение 10 МиБ и поддерживает Ping, Status и GetBlockedDomains. Код расширения в репозитории есть, но в UI текущей версии функция отключена и помечена как не проверенная в браузере.")]
story += [source("core/src/traffic.rs:18–210; core/src/sites.rs:8–187; core/src/ip_info.rs:1–73; core/src/autostart.rs:9–34; native-host/src/main.rs:39–125; ui/js/app.js:898–904.")]

# 15
story += [heading("15. Привилегии, безопасность и приватность")]
story += [heading("15.1. Матрица прав", 1)]
story += [table(["Операция", "Обычный пользователь", "Администратор"], [
    ["Чтение адаптеров, трафика, внешнего IP", "Доступно", "Доступно"],
    ["Простое завершение процессов", "Доступно при совместимом уровне токена", "Нужно для elevated целей и ряда защищённых процессов"],
    ["Автозапуск HKCU", "Доступно", "Доступно"],
    ["Включение/отключение IFEO", "Отклоняется командой", "Требуется для HKLM"],
    ["Suspend/resume IFEO в вотчере", "Не выполняется; warning в журнал", "Выполняется при смене VPN"],
    ["Включение WFP", "Отклоняется командой", "Требуется для engine и фильтров"],
    ["Остановка CoworkVMService", "Вотчер логирует ошибку; ручное полное завершение отклоняется", "SCM STOP и ожидание"],
    ["Win32_ProcessStartTrace", "Может быть недоступно; warning", "Обычно доступно, но не гарантируется политикой ОС"],
], [4.2*cm, 5.7*cm, 6.65*cm])]
story += [heading("15.2. Проверка elevation", 1)]
story += [P("is_admin открывает token текущего процесса с TOKEN_QUERY и запрашивает TokenElevation. Это проверка фактически elevated token, а не просто членства пользователя в группе администраторов. relaunch_as_admin вызывает ShellExecuteW с verb runas и текущим exe; код возврата ≤ 32 преобразуется в русское сообщение.")]
story += [heading("15.3. Минимизация собираемых данных", 1)]
story += [table(["Собирается", "Не собирается диагностикой"], [
    ["Имена/PID/parent PID, пути .exe, start_time; пакет MSIX", "Аргументы командной строки"],
    ["Состояние/режим запуска/PID/путь и зависимости связанных служб", "Содержимое консоли и вывод команд Claude"],
    ["События ProcessStartTrace и связанные TCP/UDP endpoints", "Пользовательские документы и содержимое файлов"],
    ["Строки hcsdiag list и технические warnings", "Содержимое сетевых пакетов и TLS-трафик"],
], [8.25*cm, 8.3*cm])]
story += [P("Пути могут раскрывать имя пользователя и структуру каталогов, а NetworkEvidence — локальные и внешние адреса. JSON-история не шифруется приложением и не имеет встроенной автоматической очистки. Передача снимка другому человеку должна быть осознанным экспортом.")]
story += [heading("15.4. Безопасность изменений ОС", 1)]
story += [P("IFEO удаляется только при собственном маркере; WFP-фильтры динамические; конфигурация и снимки записываются через temp + rename; дерево завершения исключает критичные процессы и браузеры. Это защитные инварианты реализации, но не абсолютная гарантия: elevated NetGuardian обладает значительными полномочиями, а ошибочно добавленный exe_name может затронуть одноимённые процессы пользователя.")]
story += note("Модель доверия", "Запускать от администратора следует только проверенную сборку. Простая блокировка по имени не проверяет цифровую подпись процесса; WFP сужает действие до полных путей, но process-watcher по-прежнему использует точное имя и родословную.", "warn")
story += [source("core/src/elevation.rs:12–82; src-tauri/src/main.rs:250–348; src-tauri/src/termination.rs:14–108; src-tauri/src/advanced_guard.rs:149–278.")]

# 16
story += [heading("16. Отказоустойчивость и диагностика сбоев")]
story += [heading("16.1. Деградация по компонентам", 1)]
story += [table(["Сбой", "Поведение реализации"], [
    ["CIM-подписка недоступна", "Warning; 15-секундное ожидание продолжается; службы/TCP/UDP собираются"],
    ["hcsdiag отсутствует", "Пустой список VM без ошибки"],
    ["TCP или UDP cmdlet завершился ошибкой", "Warning; другая часть capture сохраняется"],
    ["PowerShell вернул ненулевой код", "Весь advanced_snapshot возвращает Err; UI получает error"],
    ["Не удалось сохранить JSON-снимок", "Результат остаётся доступным; warning добавляется в snapshot"],
    ["Ошибка записи blocker.log", "Игнорируется, защитный цикл продолжается"],
    ["Ошибка WFP add/commit", "Abort; прежний набор фильтров сохраняется; watcher не останавливается"],
    ["Нет пути .exe при первом включении WFP", "Команда отклоняется и просит запустить приложение при VPN"],
    ["Служба не остановилась за 10 с", "Ошибка с кодом состояния; автозапуск не меняется"],
], [5.4*cm, 11.15*cm])]
story += [heading("16.2. Журнал как источник расследования", 1)]
story += [P("Для проблем блокировки сначала сопоставляются временные метки перехода VPN, WFP sync и process kill. Запись «нет доступного пути» означает отсутствие сохранённого существующего .exe, а не сбой самого WFP. Повторяющиеся ошибки WFP и служб подавляются по тексту/имени, чтобы журнал не заполнялся каждую секунду.")]
story += [P("Причины «процессы видны в старом снимке» следует искать в источнике данных: базовые ручные снимки UI исторические, latest advanced относится к captured_at, а history читает конкретный JSON. Ни один из этих блоков не обещает realtime без нового запуска.")]
story += [heading("16.3. Поведение при закрытии NetGuardian", 1)]
story += [P("После завершения основного процесса останавливаются вотчер и планировщик. Динамическая WFP-сессия закрывается, её фильтры исчезают. IFEO Debugger, если был активен, остаётся в реестре: при следующем запуске целевого приложения отдельный стаб сможет проверить VPN. Однако без основного процесса не будет автоматического resume/suspend, остановки Cowork и периодического process-watcher.")]
story += note("Release panic = abort", "В release-профиле panic завершает процесс без unwinding. Динамические WFP-фильтры очищаются ОС при закрытии handle, но нельзя рассчитывать на выполнение пользовательского Drop при любой аварии. IFEO требует отдельной проверки после нештатного завершения.", "warn")
story += [source("src-tauri/src/app_blocking.rs:45–65, 126–129, 265–270, 287–303, 438–444; src-tauri/src/advanced_guard.rs:149–319, 697–760; src-tauri/src/wfp.rs:148–185, 242–310; Cargo.toml:33–38.")]

# 17
story += [heading("17. Сборка и упаковка")]
story += [heading("17.1. Требования", 1)]
story += [P("Для Windows-сборки нужны Rust, Visual Studio Build Tools с компонентом разработки классических приложений C++ и Tauri CLI 2. Tauri конфигурирует NSIS как единственный target. Frontend не требует npm: ui подключается как статический frontendDist.")]
story += code("cargo install tauri-cli --version \"^2\"\n\n# Разработка\ncargo tauri dev\n\n# Релиз и NSIS\ncargo tauri build\n\n# Результат\ntarget\\release\\bundle\\nsis\\NetGuardian_0.2.0_x64-setup.exe")
story += [heading("17.2. NSIS и WebView2", 1)]
story += [P("ProductName и version равны NetGuardian 0.2.0, identifier — ru.netguardian.app. NSIS использует русский язык и icon.ico. webviewInstallMode = embedBootstrapper: установщик содержит загрузчик WebView2, который при необходимости установит рантайм. Само приложение рассчитано на Windows 10/11 x64.")]
story += [heading("17.3. Подпись и доверие к пакету", 1)]
story += [P("Установщик текущего выпуска не подписан сертификатом издателя. SmartScreen может показать «Неизвестный издатель». Технически правильная проверка — сопоставить источник, release tag, хеш файла и при необходимости самостоятельно собрать commit. Повышение прав следует выдавать только после этой проверки.")]
story += [heading("17.4. Пути, влияющие на эксплуатацию", 1)]
story += [P("IFEO и HKCU Run хранят абсолютный current_exe. Следовательно, сборка из target/debug не должна использоваться для постоянной настройки: удаление build-каталога оставит нерабочие ссылки. Для установленного экземпляра обновление с сохранением пути менее проблематично, но при смене каталога защиту нужно перенастроить.")]
story += [source("src-tauri/tauri.conf.json:1–56; Cargo.toml:33–38; core/src/ifeo.rs:45–58, 127–149; core/src/autostart.rs:12–25; README.md:96–116.")]

# 18
story += [heading("18. Тестирование и границы подтверждения")]
story += [heading("18.1. Автоматические тесты", 1)]
story += [P("Для выпуска 0.2.0 было выполнено 13 unit-тестов. Они проверяют безопасные инварианты и чистые функции, но не заменяют тесты Win32/WFP на реальной системе.")]
story += [table(["Модуль", "Количество", "Что проверено"], [
    ["core/config.rs", "4", "Legacy BlockedApp; безопасные defaults профиля и автоматики; whitelist интервалов"],
    ["src-tauri/wfp.rs", "3", "Case-insensitive дедупликация; helpers не становятся WFP roots; четыре ALE layers"],
    ["src-tauri/termination.rs", "2", "Нормализация .exe; потомки входят, protected PID исключается"],
    ["src-tauri/claude_guard.rs", "2", "Version-independent family; посторонний путь не распознаётся"],
    ["src-tauri/advanced_guard.rs", "2", "Package detection на другом диске/пользователе; clean/active history"],
], [4.4*cm, 2.0*cm, 10.15*cm])]
story += [heading("18.2. Что доказывают unit-тесты", 1)]
story += [P("Они подтверждают устойчивость базовой логики к старому JSON, отсутствие универсальных помощников в WFP roots и сохранение защищённых PID. Они не эмулируют гонки запуска процессов, права токена, поведение SCM recovery, сетевые стеки VPN, существующие соединения, отсутствие CIM-подписки или аварийное завершение основного процесса.")]
story += [heading("18.3. Полевые сценарии, требующие отдельной атрибуции", 1)]
story += [table(["Сценарий", "Почему обычный end-to-end тест недостаточен", "Контрольный признак"], [
    ["Изолированный WFP без process-kill и IFEO", "Если Claude сразу завершён, невозможно отличить сетевое действие WFP от исчезновения процесса", "Процесс остаётся жив; новые IPv4/IPv6 ALE-операции собственного .exe блокируются; после VPN фильтры удаляются"],
    ["Активность внутри WSL/HCS", "Windows-процессы и AppId не описывают весь внутренний сетевой стек VM", "Наблюдение внутри VM и сопоставление с Cowork/HCS; отдельные правила при подтверждённой необходимости"],
], [3.8*cm, 7.2*cm, 5.55*cm])]
story += [P("Комплексный пользовательский сценарий «VPN отключён → Claude закрыт → повторный запуск запрещён → VPN восстановлен» проверяет систему в целом, но не каждый барьер по отдельности. В документации специально не заявляется независимая гарантия WSL/HCS или всех возможных помощников.")]
story += note("Методика", "Для атрибуции меняйте один механизм за раз, фиксируйте config и blocker.log, затем сравнивайте новый глубокий снимок с предыдущим по captured_at. Не используйте старые PID как доказательство текущего состояния.", "info")

# 19
story += [heading("19. Ограничения и направления развития")]
story += [table(["Область", "Текущая граница", "Возможное инженерное развитие"], [
    ["VPN", "Эвристика имени адаптера; public_ip не подтверждает VPN; proxy-only не поддержан", "Проверка маршрутов/туннеля и явные профили адаптеров; диагностика ложных совпадений"],
    ["Process-watcher", "Период 1 с; зависимость от parent snapshot и прав; короткое окно запуска", "Более ранние события создания и дополнительная проверка пути/пакета без глобальных generic-правил"],
    ["IFEO", "HKLM, путь к текущему exe, lifecycle при закрытом NG; enable перезаписывает Debugger", "Backup/restore чужого Debugger и более явная проверка целостности"],
    ["WFP", "Собственные .exe, четыре ALE layers; нет generic helpers и WSL/HCS", "Изолированные тесты слоёв, контроль активных IDs и отдельная VM-политика"],
    ["Доказательства", "Parent/PID и финальный опрос; PID reuse и исчезнувшие endpoints", "Start time correlation, более длинные события и осторожная графовая атрибуция"],
    ["Службы", "Зависимости показаны, но не раскрываются рекурсивно", "Ограниченный обход графа только с дополнительными подтверждениями"],
    ["Хранение", "JSON без retention и шифрования приложением", "Настраиваемый retention, экспорт с redaction путей и адресов"],
], [2.6*cm, 7.0*cm, 6.95*cm])]
story += [Spacer(1, 8)]
story += [P("Перечисленные направления не являются уже реализованными функциями. В частности, углубление диагностики не должно автоматически расширять kill-list или WFP: любое новое правило требует отдельного критерия безопасности и проверки на чистом профиле другого компьютера.")]
story += [heading("19.1. Универсальность между компьютерами", 1)]
story += [P("Детекция Claude не привязана к ПК автора: package family, путь, PID, дерево, службы и события определяются заново. Однако профиль конфигурации не следует слепо переносить между машинами вместе с executable_paths: MSIX publisher id и расположение могут отличаться. Правильный сценарий — локальный снимок, проверка компонентов, сохранение профиля и затем включение WFP при запущенном Claude.")]
story += [source("src-tauri/src/claude_guard.rs:130–158, 228–244; src-tauri/src/wfp.rs:74–110; src-tauri/src/advanced_guard.rs:343–525.")]

# Приложение A
story += [heading("Приложение A. Карта исходных модулей")]
story += [table(["Файл", "Ключевые функции / структуры", "Роль"], [
    ["src-tauri/src/main.rs", "main, maybe_run_as_ifeo_stub, AppState, launch_original_bypassing_ifeo", "Точка входа, IPC, фоновые задачи, команды настроек и IFEO-стаб"],
    ["src-tauri/src/app_blocking.rs", "run_watcher, show_block_notice, log_line", "Секундный защитный цикл, уведомления и журнал"],
    ["src-tauri/src/termination.rs", "target_pids, collect_tree, protected_pids, query_service, stop_service", "Общие безопасные операции над процессами и SCM"],
    ["src-tauri/src/wfp.rs", "WfpController, discover_paths, existing_paths, sync", "AppId, фильтры, транзакции и динамическая сессия"],
    ["src-tauri/src/claude_guard.rs", "scan_claude, package_from_path, claude_save_profile, plan_for, claude_execute_shutdown", "Базовый снимок, профиль, симуляция и полное завершение"],
    ["src-tauri/src/advanced_guard.rs", "advanced_snapshot, run_capture, run_monitor, save_snapshot, history_entry", "CIM/PowerShell-наблюдение, доказательства, история и автоматика"],
    ["core/src/config.rs", "AppConfig, BlockedApp, ShutdownProfile, load/save_config", "Схема, defaults, debug isolation и атомарная запись"],
    ["core/src/vpn.rs", "list_adapters, find_vpn_adapter, detect_vpn_status", "IpHelper и комбинированный статус VPN"],
    ["core/src/ifeo.rs", "enable/disable, suspend/resume, is_guard_enabled", "HKLM Debugger и собственный маркер"],
    ["core/src/elevation.rs", "is_admin, relaunch_as_admin", "TokenElevation и UAC runas"],
    ["core/src/traffic.rs", "TrafficMonitor, Sample", "Поинтерфейсные deltas и серии в памяти"],
    ["core/src/sites.rs", "SiteMonitor, check_url", "Пятиминутные HTTP-проверки и история"],
    ["core/src/ip_info.rs", "get_public_ip_info", "Внешний IP и геоданные"],
    ["core/src/autostart.rs", "set_run_on_startup, is_run_on_startup_set", "HKCU Run"],
    ["native-host/src/main.rs", "read_message, write_message, Request", "Native Messaging и общий core"],
    ["src-tauri/tauri.conf.json", "app, security, bundle", "Окна, CSP, tray, NSIS и WebView2"],
], [4.0*cm, 6.5*cm, 6.05*cm])]

# Приложение B
story += [heading("Приложение B. Команды Tauri по областям")]
story += [heading("B.1. Состояние и вспомогательные функции", 1)]
story += [table(["Команда", "Назначение"], [
    ["get_config / save_config", "Получить клон AppConfig / атомарно сохранить и заменить state"],
    ["get_vpn_status / list_adapters", "Комбинированный статус VPN / сырые адаптеры"],
    ["traffic_sample / traffic_interfaces / traffic_snapshot", "Добавить точку / перечислить интерфейсы / получить серии и суммы"],
    ["get_public_ip", "Запросить внешний IP и связанные поля"],
    ["sites_tick / sites_list / sites_add / sites_remove", "Проверки и управление URL"],
    ["set_autostart / is_autostart_set", "Установить / прочитать HKCU Run"],
    ["is_admin / relaunch_as_admin", "TokenElevation / ShellExecute runas"],
], [6.3*cm, 10.25*cm])]
story += [heading("B.2. Блокировка приложений и доменов", 1)]
story += [table(["Команда", "Побочные эффекты"], [
    ["blocked_apps_list / add / remove / set_enabled", "CRUD списка; remove пытается снять собственный IFEO"],
    ["blocked_apps_set_wfp", "Проверяет admin и пути; меняет wfp_enabled и executable_paths; вотчер применяет фильтры"],
    ["blocked_apps_enable_ifeo / disable_ifeo", "Проверяет admin; меняет HKLM и ifeo_enabled"],
    ["blocked_domains_list / add / remove / set_enabled", "CRUD доменов для native host; UI расширения в текущей версии отключён"],
], [6.7*cm, 9.85*cm])]
story += [heading("B.3. Claude", 1)]
story += [table(["Команда", "Результат"], [
    ["claude_diagnostic_snapshot", "Синхронный DiagnosticSnapshot без сохранения"],
    ["claude_save_profile", "Валидированный ShutdownProfile и обнаруженные CORE-пути в config"],
    ["claude_simulate_shutdown", "ShutdownPlan без kill/stop"],
    ["claude_execute_shutdown", "ShutdownReport после реального завершения"],
    ["claude_advanced_snapshot", "15-секундный AdvancedSnapshot, manual lock и JSON"],
    ["claude_latest_advanced_snapshot", "Клон последнего успешного результата из памяти"],
    ["claude_snapshot_history", "Сводные записи всех читаемых JSON, newest first"],
    ["claude_open_snapshots_folder", "Explorer в snapshots"],
    ["claude_set_snapshot_automation", "Валидация и сохранение on_startup / interval"],
], [6.7*cm, 9.85*cm])]
story += [source("Полный порядок регистрации: src-tauri/src/main.rs:536–573.")]

# Приложение C
story += [heading("Приложение C. Справочник JSON-снимка")]
story += [heading("C.1. Процессы и службы", 1)]
story += [table(["Объект / поля", "Комментарий"], [
    ["PackageSnapshot: name, version, family, install_location", "Извлекается из пути, может отсутствовать"],
    ["ObservedProcess: name, process_id, parent_process_id, executable_path, start_time, relation", "relation = core / descendant; путь может быть null"],
    ["ServiceSnapshot: name, state, process_id", "Базовый Cowork: stopped / stop_pending / running / other"],
    ["ServiceEvidence: + display_name, start_mode, executable_path, required_services, dependent_services, relation, evidence", "Глубокий результат только для связанных служб"],
], [7.7*cm, 8.85*cm])]
story += [heading("C.2. События и сеть", 1)]
story += [table(["Объект / поля", "Комментарий"], [
    ["LaunchEvent: process_name, process_id, parent_process_id, executable_path, observed_at, relation, evidence", "Путь может быть null, если процесс завершился до CIM-запроса"],
    ["NetworkEvidence: protocol, state, local_address, local_port, remote_address, remote_port, owner_process_id, process_name, relation", "TCP state из Windows; UDP = bound, remote = пусто / 0"],
    ["SnapshotHistoryEntry: file_name, captured_at, trigger, initial/final process count, service/running counts, launch/connection counts, has_activity", "Сводка вычисляется заново при чтении файла"],
], [7.7*cm, 8.85*cm])]
story += [heading("C.3. Миниатюрный пример структуры", 1)]
story += [P("Ниже показана форма документа, а не реальный снимок. Значения намеренно условны; фактические записи могут содержать пустые массивы и warnings.")]
story += code('''{
  "captured_at": 1782712345,
  "observation_seconds": 15,
  "initial_process_count": 4,
  "trigger": "manual",
  "snapshot": {
    "package": {"name": "Claude", "version": "...", "family": "..."},
    "processes": [],
    "services": [],
    "virtual_machines": [],
    "warnings": []
  },
  "services": [{
    "name": "CoworkVMService",
    "state": "Stopped",
    "relation": "confirmed",
    "evidence": "Путь службы находится внутри пакета Claude"
  }],
  "launch_events": [],
  "connections": [],
  "warnings": []
}''')
story += note("Перед экспортом", "Проверьте executable_path, install_location, IP-адреса, имена адаптеров и любые технические пути. Не публикуйте весь каталог snapshots без необходимости: достаточно конкретного JSON за нужное captured_at.", "warn")

# Приложение D
story += [heading("Приложение D. Краткий глоссарий")]
story += [table(["Термин", "Значение в NetGuardian"], [
    ["ALE", "Application Layer Enforcement — слои WFP, где правила связываются с AppId приложения"],
    ["AppId", "WFP-представление полного пути .exe, получаемое FwpmGetAppIdFromFileName0"],
    ["IFEO", "Image File Execution Options; значение Debugger перенаправляет запуск на стаб"],
    ["SCM", "Service Control Manager; штатно останавливает CoworkVMService без прямого kill PID"],
    ["Seed / root PID", "Процесс, совпавший с разрешённым именем профиля; начало обхода дерева"],
    ["Protected PID", "NetGuardian и его родственники, критичные Windows-процессы и поддерживаемые браузеры"],
    ["approved_helpers", "Метаданные интерфейса; не самостоятельные WFP/process roots"],
    ["confirmed", "Связь по пакетному пути, известному компоненту или корневому PID"],
    ["probable", "Косвенная связь по родителю, дереву или событию; не основание для автоматического запрета"],
    ["wfp_ready", "Конфигурационное условие enabled && wfp_enabled для Claude; не запрос активных фильтров"],
    ["Dynamic WFP session", "Сессия, объекты которой удаляются при закрытии engine handle"],
    ["Read-only-снимок", "Наблюдение без kill/stop, смены профиля и WFP; JSON-архивирование допускается"],
], [4.4*cm, 12.15*cm])]
story += [Spacer(1, 14)]
story += note("Итог", "NetGuardian 0.2.0 сочетает реактивное завершение процессов, превентивный IFEO и динамический сетевой WFP-карантин. Для Claude добавлена доказательная диагностика, которая намеренно отделена от правил принуждения. Безопасная интерпретация системы всегда учитывает состояние VPN, права, полный путь .exe, актуальность captured_at и границы WSL/HCS.", "ok")
story += [Spacer(1, 10), P("Основа: NetGuardian 0.2.0, commit <b>fa8a3c7cf7c0a97c8b754f85bb77cc6fe092fbbd</b>.<br/>Проект: github.com/Inferno2612/NetGuardian<br/>Документ сгенерирован из проверенных исходников; реальный VPN при подготовке PDF не изменялся.", "TechSmall")]

# Убираем случайный маркер пустой страницы только естественным потоком; multiBuild нужен для TOC.
doc.multiBuild(story)
print(OUT)
