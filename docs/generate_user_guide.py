from pathlib import Path
import os
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, PageBreak,
    Image, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "NetGuardian-User-Guide.pdf"
IMAGES = ROOT / "docs" / "images" / "guide"
PAGE_W, PAGE_H = A4
ACCENT = HexColor("#167D73")
DARK = HexColor("#20312F")
BODY = HexColor("#333A39")
MUTED = HexColor("#66716F")
LIGHT = HexColor("#F2F6F5")
RULE = HexColor("#9AA9A6")

regular = os.environ.get("DAIMON_CJK_FONT_REGULAR")
bold = os.environ.get("DAIMON_CJK_FONT_BOLD")
if not regular or not bold:
    raise RuntimeError("Не найдены управляемые шрифты Daimon")
pdfmetrics.registerFont(TTFont("Guide", regular))
pdfmetrics.registerFont(TTFont("Guide-Bold", bold))
pdfmetrics.registerFontFamily("Guide", normal="Guide", bold="Guide-Bold", italic="Guide", boldItalic="Guide-Bold")

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="GuideBody", fontName="Guide", fontSize=10, leading=15.2, textColor=BODY, spaceAfter=7))
styles.add(ParagraphStyle(name="GuideSmall", parent=styles["GuideBody"], fontSize=8.5, leading=12.5, textColor=MUTED))
styles.add(ParagraphStyle(name="GuideH1", fontName="Guide-Bold", fontSize=19, leading=24, textColor=DARK, spaceBefore=3, spaceAfter=11))
styles.add(ParagraphStyle(name="GuideH2", fontName="Guide-Bold", fontSize=13.5, leading=18, textColor=ACCENT, spaceBefore=11, spaceAfter=7))
styles.add(ParagraphStyle(name="GuideH3", fontName="Guide-Bold", fontSize=11, leading=15, textColor=DARK, spaceBefore=8, spaceAfter=5))
styles.add(ParagraphStyle(name="GuideBullet", parent=styles["GuideBody"], leftIndent=15, firstLineIndent=-9, bulletIndent=3, spaceAfter=5))
styles.add(ParagraphStyle(name="GuideStep", parent=styles["GuideBody"], leftIndent=22, firstLineIndent=-22, spaceAfter=7))
styles.add(ParagraphStyle(name="GuideCaption", fontName="Guide", fontSize=8.2, leading=11, textColor=MUTED, alignment=TA_CENTER, spaceBefore=5, spaceAfter=8))
styles.add(ParagraphStyle(name="GuideNote", parent=styles["GuideBody"], leftIndent=12, rightIndent=8, borderColor=ACCENT, borderWidth=0, borderPadding=8, backColor=LIGHT, spaceBefore=7, spaceAfter=9))
styles.add(ParagraphStyle(name="CoverTitle", fontName="Guide-Bold", fontSize=30, leading=37, alignment=TA_CENTER, textColor=DARK))
styles.add(ParagraphStyle(name="CoverSub", fontName="Guide", fontSize=13, leading=20, alignment=TA_CENTER, textColor=MUTED))
styles.add(ParagraphStyle(name="TOCTitle", fontName="Guide-Bold", fontSize=19, leading=24, textColor=DARK, spaceAfter=14))
styles.add(ParagraphStyle(name="TableCell", fontName="Guide", fontSize=8.8, leading=12.5, textColor=BODY))
styles.add(ParagraphStyle(name="TableHead", fontName="Guide-Bold", fontSize=8.8, leading=12.5, textColor=DARK))


def P(text, style="GuideBody"):
    return Paragraph(text, styles[style])


def bullet(text):
    return Paragraph("• " + text, styles["GuideBullet"])


def step(number, text):
    return Paragraph(f"<b>{number}.</b> {text}", styles["GuideStep"])


def note(text):
    return P(text, "GuideNote")


class GuideDoc(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and hasattr(flowable, "toc_level"):
            level = flowable.toc_level
            text = flowable.toc_text
            key = flowable.bookmark
            self.notify("TOCEntry", (level, text, self.page, key))


heading_number = 0


def heading(text, level=0):
    global heading_number
    heading_number += 1
    key = f"section-{heading_number}"
    style = "GuideH1" if level == 0 else "GuideH2" if level == 1 else "GuideH3"
    paragraph = Paragraph(f'<a name="{key}"/>{text}', styles[style])
    paragraph.toc_level = level
    paragraph.toc_text = text
    paragraph.bookmark = key
    paragraph.keepWithNext = True
    return paragraph


def figure(filename, caption, width=16.8*cm):
    path = IMAGES / filename
    with PILImage.open(path) as source:
        w, h = source.size
    image = Image(str(path), width=width, height=width*h/w)
    return [image, P(caption, "GuideCaption")]


def table(headers, rows, widths):
    data = [[P(h, "TableHead") for h in headers]]
    data.extend([[P(str(cell), "TableCell") for cell in row] for row in rows])
    result = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 1.3, DARK),
        ("LINEBELOW", (0, 0), (-1, 0), 0.65, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 1.3, DARK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))
    return result


def page(canvas, doc):
    canvas.saveState()
    canvas.setTitle("NetGuardian 0.2.0 — руководство пользователя")
    canvas.setAuthor("NetGuardian")
    if doc.page > 1:
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.4)
        canvas.line(2.1*cm, PAGE_H-1.35*cm, PAGE_W-2.1*cm, PAGE_H-1.35*cm)
        canvas.setFont("Guide", 7.8)
        canvas.setFillColor(MUTED)
        canvas.drawString(2.1*cm, PAGE_H-1.15*cm, "NetGuardian 0.2.0 · Руководство пользователя")
        canvas.drawRightString(PAGE_W-2.1*cm, 1.15*cm, f"Страница {doc.page}")
        canvas.drawString(2.1*cm, 1.15*cm, "Windows 10/11")
    canvas.restoreState()


OUT.parent.mkdir(parents=True, exist_ok=True)
doc = GuideDoc(
    str(OUT), pagesize=A4, leftMargin=2.1*cm, rightMargin=2.1*cm,
    topMargin=1.8*cm, bottomMargin=1.75*cm,
    title="NetGuardian 0.2.0 — руководство пользователя",
    author="NetGuardian", subject="Установка, настройка защиты Claude и диагностика",
)
frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
doc.addPageTemplates([PageTemplate(id="guide", frames=[frame], onPage=page)])
story = []

# Cover
story += [Spacer(1, 2.2*cm)]
logo = ROOT / "ui" / "img" / "logo.png"
if logo.exists():
    story += [Image(str(logo), width=2.7*cm, height=2.7*cm, hAlign="CENTER"), Spacer(1, 0.9*cm)]
story += [
    P("NetGuardian", "CoverTitle"),
    Spacer(1, 0.25*cm),
    P("Руководство пользователя", "CoverSub"),
    Spacer(1, 0.5*cm),
    P("Защита приложений при отключении VPN<br/>и полное завершение Claude", "CoverSub"),
    Spacer(1, 3.0*cm),
    P("Версия 0.2.0 · Windows 10/11 · Русский язык", "CoverSub"),
    Spacer(1, 0.5*cm),
    P("Скриншоты записаны в чистом профиле приложения.<br/>VPN во время подготовки руководства не отключался.", "GuideSmall"),
    PageBreak(),
]

story += [P("Содержание", "TOCTitle")]
toc = TableOfContents()
toc.levelStyles = [
    ParagraphStyle(name="TOC0", fontName="Guide-Bold", fontSize=9.2, leading=13, leftIndent=0, firstLineIndent=0, textColor=DARK),
    ParagraphStyle(name="TOC1", fontName="Guide", fontSize=8.4, leading=11, leftIndent=15, firstLineIndent=0, textColor=BODY),
    ParagraphStyle(name="TOC2", fontName="Guide", fontSize=8, leading=10, leftIndent=28, firstLineIndent=0, textColor=MUTED),
]
story += [toc, PageBreak()]

story += [heading("1. Назначение и принцип работы")]
story += [P("NetGuardian — десктопное приложение для Windows, которое следит за виртуальным адаптером VPN и ограничивает работу выбранных программ, когда VPN отключён. Основной сценарий этого руководства — защита Claude: при потере VPN приложение должно завершиться, не запуститься повторно и не создать новые сетевые подключения через собственные исполняемые файлы.")]
story += [heading("Три уровня защиты", 1)]
story += [table(["Механизм", "Что делает при потере VPN", "Когда использовать"], [
    ["Простая блокировка", "Раз в секунду находит выбранные программы и завершает их процессы.", "Всегда как базовый уровень. Не требует прав администратора."],
    ["Надёжная (IFEO)", "Средствами Windows запрещает повторный запуск выбранного .exe.", "Чтобы программа не успевала открыться снова. Нужны права администратора."],
    ["WFP-карантин", "Блокирует новые входящие и исходящие подключения собственных .exe по IPv4 и IPv6.", "Как дополнительный сетевой барьер. Нужны права администратора и запущенное приложение при первой настройке."],
], [3.0*cm, 7.2*cm, 6.4*cm])]
story += [Spacer(1, 10), heading("Модуль диагностики Claude", 1)]
story += [P("Встроенный модуль самостоятельно определяет установленный пакет Claude на конкретном компьютере. Он находит корневые процессы <b>claude.exe</b>, подтверждённых потомков и службу <b>CoworkVMService</b>. Версия пакета, пути, PID и состояние служб не зашиты в приложение: они считываются заново на каждом ПК.")]
story += [bullet("Два обычных снимка помогают сравнить состояние с открытым окном и после закрытия крестиком.")]
story += [bullet("Глубокий снимок наблюдает 15 секунд за короткоживущими процессами, связанными службами и TCP/UDP-соединениями связанных PID.")]
story += [bullet("Индивидуальный профиль содержит имена процессов и служб, а не временные PID. Симуляция показывает план, ничего не завершая.")]
story += [bullet("Автоматические снимки при запуске и по расписанию сохраняют историю в JSON. Их результаты не меняют правила блокировки автоматически.")]
story += [note("<b>Важно:</b> диагностика только читает состояние Windows. Кнопки «Сохранить профиль» и «Полное завершение сейчас» — отдельные действия пользователя. Универсальные node.exe, python.exe и cmd.exe не становятся самостоятельными целями только потому, что обнаружены среди потомков.")]

story += [PageBreak(), heading("2. Требования и установка")]
story += [heading("Что подготовить", 1)]
story += [bullet("Windows 10 или Windows 11, 64-разрядная версия.")]
story += [bullet("VPN-клиент с виртуальным адаптером: Amnezia/AmneziaWG, Hiddify в режиме TUN, WireGuard, OpenVPN/TAP или аналог.")]
story += [bullet("Права администратора для IFEO, WFP, остановки CoworkVMService и наиболее полного журнала запуска процессов.")]
story += [bullet("Установленный Claude Desktop. Перед полным завершением сохраните в нём работу.")]
story += [P("WebView2 уже встроен в Windows 11. В Windows 10 установщик NetGuardian при необходимости установит этот компонент.")]
story += [heading("Установка из готового пакета", 1)]
story += [step(1, "Откройте страницу <b>Releases</b> репозитория <b>Inferno2612/NetGuardian</b> и выберите релиз <b>v0.2.0</b>.")]
story += [step(2, "Скачайте файл <b>NetGuardian_0.2.0_x64-setup.exe</b>. PDF-инструкция приложена к тому же релизу отдельным файлом.")]
story += [step(3, "Запустите установщик и следуйте экранам мастера. После установки откройте NetGuardian через меню «Пуск».")]
story += [step(4, "Для полной защиты закройте обычное окно, снова откройте NetGuardian через контекстное меню <b>«Запуск от имени администратора»</b> и подтвердите UAC.")]
story += [note("Установщик не подписан сертификатом издателя. Если SmartScreen показывает предупреждение, проверьте имя файла и источник загрузки. При доверии к этому выпуску нажмите «Подробнее» → «Выполнить в любом случае». Исходный код открыт для проверки и самостоятельной сборки.")]
story += [heading("Что не подходит для определения VPN", 1)]
story += [P("Режим системного прокси без виртуального адаптера не позволяет NetGuardian надёжно определить подключение. Включите TUN/WireGuard/AmneziaWG-режим в VPN-клиенте. Статус виден на вкладке «Обзор» и в нижней панели.")]

story += [PageBreak(), heading("3. Первый запуск: VPN и Claude")]
story += [step(1, "Подключите VPN и дождитесь устойчивого соединения.")]
story += [step(2, "Запустите NetGuardian от администратора. На вкладке «Обзор» должно быть написано <b>«VPN подключён»</b>, а рядом — имя виртуального адаптера.")]
story += [step(3, "Запустите Claude при включённом VPN. Это необходимо, чтобы NetGuardian обнаружил полные пути его собственных .exe для WFP.")]
story += [step(4, "Проверьте счётчик «Под блокировкой». В новом профиле он равен нулю, пока приложения не добавлены.")]
story += figure("01-overview.png", "Рисунок 1. Чистый профиль: VPN определён, приложений в списке защиты пока нет.")
story += [P("Если VPN подключён, а статус не меняется, откройте «Настройки → Сетевые адаптеры». Инструкция по этому случаю приведена в разделе 12.")]

story += [PageBreak(), heading("4. Добавление Claude в список защиты")]
story += [step(1, "Перейдите на вкладку <b>«Блокировка»</b>.")]
story += [step(2, "В поле «Файл» введите <b>claude.exe</b>. Регистр букв не важен. Не указывайте ярлык .lnk.")]
story += [step(3, "В поле «Название» введите понятное имя, например <b>Claude</b>, и нажмите <b>«Добавить»</b>.")]
story += figure("02-empty-blocking.png", "Рисунок 2. Пустая вкладка «Блокировка» до добавления приложений.")
story += [P("Имя исполняемого файла другого приложения можно посмотреть в Диспетчере задач: «Подробности» → столбец «Имя». Для Claude используется именно claude.exe.")]

story += [PageBreak(), heading("5. Включение трёх уровней защиты")]
story += figure("04-claude-added.png", "Рисунок 3. После добавления автоматически включена простая блокировка.")
story += [step(1, "Оставьте переключатель <b>«Простая»</b> включённым.")]
story += [step(2, "Включите <b>«Надёжная»</b>. NetGuardian создаст системный IFEO-перехват для claude.exe.")]
story += [step(3, "При запущенном Claude и активном VPN включите <b>WFP</b>. Дождитесь сообщения о настройке карантина.")]
story += [step(4, "Убедитесь, что все три переключателя активны, а подсказка внизу страницы сообщает «Запущено от администратора».")]

story += [PageBreak(), heading("6. Как ведут себя режимы")]
story += figure("05-protection-enabled.png", "Рисунок 4. Для Claude включены простая блокировка, IFEO и WFP.")
story += [heading("Пока VPN подключён", 1)]
story += [P("Claude работает обычно. NetGuardian временно снимает IFEO-перехват, чтобы многопроцессные приложения на Chromium запускались корректно. Динамические WFP-фильтры карантина не применяются.")]
story += [heading("Когда VPN отключается", 1)]
story += [P("Простой вотчер завершает процессы выбранного приложения, IFEO запрещает повторный запуск, WFP запрещает новые входящие и исходящие подключения сохранённых собственных .exe по IPv4/IPv6. Для сохранённого профиля Claude дополнительно останавливаются его подтверждённые компоненты и CoworkVMService.")]
story += [heading("Когда VPN восстанавливается", 1)]
story += [P("NetGuardian снимает временные ограничения и позволяет запускать приложение. WFP использует динамическую сессию: фильтры удаляются при восстановлении VPN или выходе NetGuardian и не остаются в системе «забытыми» после аварийного завершения.")]
story += [note("WFP — второй барьер, а не самостоятельная гарантия изоляции всех возможных помощников. Карантин ограничивается сохранёнными собственными .exe; сетевой стек внутри WSL/HCS может требовать отдельной диагностики.")]

story += [PageBreak(), heading("7. Первый и второй снимки Claude")]
story += [heading("Снимок при запущенном Claude", 1)]
story += [step(1, "Откройте Claude и дождитесь загрузки окна.")]
story += [step(2, "В карточке «Claude — диагностика и полное завершение» нажмите <b>«1. Снимок при запущенном Claude»</b>.")]
story += [step(3, "Дождитесь появления списка. Он содержит процессы, службу и технические сведения на момент сканирования.")]
story += [heading("Снимок после закрытия крестиком", 1)]
story += [step(1, "Закройте окно Claude обычным крестиком. Не завершайте процессы через Диспетчер задач.")]
story += [step(2, "Подождите 10–15 секунд и нажмите <b>«2. Снимок после закрытия крестиком»</b>.")]
story += [step(3, "Сравните количество процессов. Оставшиеся записи помогают определить, что продолжает работать в фоне.")]
story += [note("Оба снимка являются историческими результатами настройки. Их PID не следует воспринимать как текущие процессы спустя время. Актуальная глубокая диагностика выводится отдельно.")]

story += [PageBreak(), heading("8. Проверка двух снимков")]
story += figure("07-two-snapshots.png", "Рисунок 5. Пример: процессы Claude остались после обычного закрытия окна крестиком.")
story += [P("В списке можно оставить отметки на подтверждённых компонентах. Корневой claude.exe обязателен. Помощники включаются в профиль как потомки Claude, а не как самостоятельные глобальные цели. Службу CoworkVMService можно остановить только при запуске NetGuardian от администратора.")]
story += [P("Опции «Завершать подтверждённых потомков Claude» и «Останавливать CoworkVMService» по умолчанию включены. Тип автозапуска службы не меняется.")]

story += [PageBreak(), heading("9. Сохранение профиля и симуляция")]
story += [step(1, "Нажмите <b>«Сохранить профиль»</b>. Статус карточки изменится с «Профиль не сохранён» на количество процессов и служб.")]
story += [step(2, "Нажмите <b>«Симуляция»</b>. Прочитайте, какие процессы и службы обнаружены сейчас.")]
story += [step(3, "Убедитесь, что в конце отчёта написано: <b>«Симуляция ничего не завершила и не остановила»</b>.")]
story += [step(4, "Реальное завершение выполняйте кнопкой <b>«Полное завершение сейчас»</b> только после сохранения работы в Claude. Потребуется отдельное подтверждение.")]
story += figure("08-profile-simulation.png", "Рисунок 6. Сохранённый профиль и результат безопасной симуляции.")

story += [PageBreak(), heading("10. Автоматические снимки")]
story += [P("В новой конфигурации по умолчанию включены снимок при запуске NetGuardian и периодический мониторинг раз в 15 минут. Автоматика работает только когда для Claude включены простая блокировка и WFP.")]
story += [step(1, "Включите или отключите <b>«Снимок при запуске NetGuardian»</b>.")]
story += [step(2, "В списке <b>«Периодический мониторинг»</b> выберите: выключено, 5, 15, 30 минут или раз в час.")]
story += [step(3, "Проверьте строку состояния: она должна начинаться с <b>«WFP для Claude включён»</b>. Иначе настройки сохранены, но ожидают активации защиты.")]
story += figure("06-automatic-snapshots.png", "Рисунок 7. Автоматический запуск и период 15 минут активны при включённом WFP.")
story += [P("Если ручное наблюдение уже идёт, автоматический цикл не ставит второй снимок в очередь, а пропускается. Результат наблюдения не меняет профиль завершения или WFP-фильтры.")]

story += [PageBreak(), heading("11. Глубокий снимок")]
story += [step(1, "Нажмите <b>«Глубокий снимок · наблюдение 15 с»</b>. Во время наблюдения можно обычно пользоваться Claude или закрыть его крестиком.")]
story += [step(2, "Дождитесь завершения. В сводке показываются число процессов в начале и конце, служб, событий запуска и соединений.")]
story += [step(3, "Изучите карточки служб, событий и сетевой активности. Метка «подтверждено» означает связь с пакетом или известным компонентом; «вероятно» — косвенные доказательства.")]
story += figure("09-deep-snapshot.png", "Рисунок 8. Результат глубокого снимка и карточка CoworkVMService с зависимостями.")
story += [P("Для журнала короткоживущих процессов обычно нужны права администратора. Если подписка на события недоступна, остальные части снимка всё равно собираются, а предупреждение отображается в интерфейсе.")]

story += [PageBreak(), heading("12. История и экспорт результатов")]
story += [P("Каждый ручной или автоматический глубокий снимок сохраняется в отдельный JSON-файл. В интерфейсе выводятся последние 20 записей с датой, источником запуска и итоговыми счётчиками.")]
story += [step(1, "Прокрутите карточку Claude до раздела <b>«История снимков»</b>.")]
story += [step(2, "Нажмите <b>«Открыть папку»</b> — откроется Проводник в каталоге <b>%APPDATA%\\NetGuardian\\snapshots</b>.")]
story += [step(3, "Для передачи результата специалисту скопируйте нужный .json. Перед публикацией проверьте пути и сетевые адреса внутри файла.")]
story += figure("10-snapshot-history.png", "Рисунок 9. История снимков, счётчики активности и кнопка открытия папки.")
story += [heading("Что находится в JSON", 1)]
story += [bullet("Время, длительность и источник наблюдения; имена и PID процессов, пути к .exe, состояния служб и зависимости.")]
story += [bullet("События запуска и TCP/UDP-записи только связанных PID, включая локальные и удалённые адреса/порты.")]
story += [bullet("Предупреждения и доступные сведения о HCS VM.")]
story += [P("Содержимое консоли, пользовательские файлы и аргументы командной строки не собираются. Результаты глубокого снимка не превращаются в правила блокировки без отдельного решения пользователя.")]

story += [PageBreak(), heading("13. Автозапуск и диагностика адаптера")]
story += [heading("Автозапуск", 1)]
story += [P("На вкладке «Настройки» включите <b>«Запускать при включении компьютера»</b>, чтобы защита начинала работать после входа в Windows. Автозапуск и IFEO привязаны к пути установленного NetGuardian: настраивайте их из установленной копии, а не из папки сборки.")]
story += [heading("Проверка сетевых адаптеров", 1)]
story += [step(1, "Нажмите <b>«Показать»</b> рядом с заголовком «Сетевые адаптеры».")]
story += [step(2, "Найдите активный виртуальный адаптер VPN и его настоящее имя/описание.")]
story += [step(3, "Если NetGuardian его не распознаёт, добавьте уникальную подстроку в список <b>vpn_adapter_hints</b> файла <b>%APPDATA%\\NetGuardian\\config.json</b>. Перезапустите приложение.")]
story += figure("11-settings.png", "Рисунок 10. Автозапуск и инструмент просмотра сетевых адаптеров.")
story += [P("По умолчанию распознаются подстроки wintun, wireguard, amneziawg, hiddify, sing-box, tun и tap. Встроенные Teredo, ISATAP, 6to4, Loopback и Bluetooth исключаются.")]

story += [PageBreak(), heading("14. Поведение при потере VPN и контрольный тест")]
story += [heading("Ожидаемая последовательность", 1)]
story += [step(1, "Сохраните работу в Claude. Убедитесь, что VPN подключён, три режима защиты активны и профиль Claude сохранён.")]
story += [step(2, "Отключите VPN штатной кнопкой VPN-клиента. Не закрывайте NetGuardian.")]
story += [step(3, "Claude должен завершиться. При попытке повторного запуска IFEO должен показать предупреждение NetGuardian и не дать приложению открыться.")]
story += [step(4, "Сделайте глубокий снимок. Служба и процессы могут отображаться в ранее сохранённой истории — смотрите время и итоговые счётчики последнего наблюдения.")]
story += [step(5, "Включите VPN, дождитесь статуса «VPN подключён» и только затем снова запустите Claude.")]
story += [note("Для проверки сетевого барьера отдельно от завершения процессов нужен изолированный тест с активным процессом и отключёнными другими механизмами. Обычный сценарий с одновременной простой блокировкой и IFEO не позволяет атрибутировать результат именно WFP.")]
story += [heading("Почему старые процессы видны в ручном снимке", 1)]
story += [P("Блок «Ручные снимки для настройки профиля» хранит результаты кнопок 1 и 2 на момент их создания. Он не обновляется в реальном времени. Ориентируйтесь на блок «Последний глубокий снимок» и дату в его правом верхнем углу.")]

story += [PageBreak(), heading("15. Устранение неполадок")]
story += [table(["Симптом", "Проверка и решение"], [
    ["WFP не включается", "Запустите NetGuardian от администратора, включите VPN и откройте Claude. Повторите включение WFP после загрузки Claude."],
    ["Не останавливается CoworkVMService", "Проверьте запуск от администратора и включённую опцию остановки службы. Тип автозапуска службы вручную менять не нужно."],
    ["Claude снова открывается без VPN", "Включите «Надёжную» и «Простую», убедитесь, что NetGuardian запущен. Проверьте, что в списке именно claude.exe."],
    ["VPN подключён, но статус неверен", "Переключите VPN-клиент в TUN/WireGuard-режим. Откройте список адаптеров и добавьте подходящую подстроку в vpn_adapter_hints."],
    ["Нет событий запуска", "Запустите от администратора и повторите глубокий снимок, одновременно открывая или закрывая Claude. Проверьте предупреждения результата."],
    ["Автоматические снимки не идут", "Проверьте простую блокировку и WFP для Claude, настройки запуска/периода и то, не выполняется ли другое наблюдение."],
    ["После сбоя остался IFEO-запрет", "Выключите «Надёжную» в NetGuardian. В аварийном случае удалите только подраздел claude.exe в HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Image File Execution Options."],
], [5.0*cm, 11.6*cm])]
story += [Spacer(1, 10), P("Журнал блокировок находится в <b>%APPDATA%\\NetGuardian\\blocker.log</b>, настройки — в <b>config.json</b>. Не удаляйте эти файлы при работающем приложении.")]

story += [PageBreak(), heading("16. Дополнительные функции")]
story += [heading("Обзор и трафик", 1)]
story += [P("На главной странице отображаются состояние VPN, выбранный адаптер, график скорости, объём трафика за последний час и с момента загрузки ПК. Трафик считается по каждому интерфейсу отдельно, чтобы не удваивать один поток на VPN- и физическом адаптерах.")]
story += [heading("Мониторинг сайтов", 1)]
story += [P("На вкладке «Сайты» добавьте URL или домен. NetGuardian проверяет доступность раз в 5 минут и показывает HTTP-код, время ответа и момент последней проверки. Число сайтов не ограничено.")]
story += [heading("«Как меня видят»", 1)]
story += [P("Кнопка «Обновить» запрашивает внешний IP, страну, регион, город, провайдера, организацию, AS и часовой пояс. Эти данные получает внешний сервис определения IP; не публикуйте снимок экрана, если не хотите раскрывать их.")]
story += [heading("Блокировка ссылок", 1)]
story += [P("Браузерное расширение и нативный хост находятся в разработке и отключены в интерфейсе текущей версии. Их наличие в исходниках не означает готовность к использованию.")]

story += [PageBreak(), heading("17. Контрольный список перед передачей другому пользователю")]
story += [table(["Проверка", "Готовый признак"], [
    ["Установка", "NetGuardian 0.2.0 запускается из меню «Пуск»; доступен запуск от администратора."],
    ["VPN", "На «Обзоре» отображается «VPN подключён» и правильный виртуальный адаптер."],
    ["Claude", "Добавлен claude.exe, приложение запущено при VPN."],
    ["Три режима", "Простая, Надёжная и WFP включены."],
    ["Профиль", "Созданы два снимка, сохранён профиль, симуляция показывает ожидаемые цели."],
    ["Диагностика", "Глубокий снимок завершается за 15 секунд, карточки результатов читаются."],
    ["Автоматика", "Выбраны запуск при старте и нужный период; строка состояния подтверждает WFP."],
    ["История", "«Открыть папку» ведёт в snapshots, новый JSON соответствует времени наблюдения."],
    ["Полевой тест", "После сохранения работы проверены потеря VPN, запрет повторного запуска и восстановление."],
], [4.3*cm, 12.3*cm])]
story += [Spacer(1, 14), note("<b>Готово.</b> После этой настройки не нужно вручную запускать проверку каждый раз: защита действует в фоне, а снимки создаются по выбранному расписанию. Перед реальным полным завершением Claude всегда сохраняйте текущую работу.")]
story += [Spacer(1, 18), P("Проект: <a href='https://github.com/Inferno2612/NetGuardian' color='#167D73'>github.com/Inferno2612/NetGuardian</a><br/>Версия руководства: 0.2.0.", "GuideSmall")]

doc.multiBuild(story)
print(OUT)
