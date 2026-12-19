import re
import sys, os
import subprocess, platform
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QPushButton, QLabel,
    QTabWidget, QGridLayout, QLineEdit, QFrame, QHBoxLayout,
    QMessageBox, QComboBox, QCheckBox, QSpinBox, QInputDialog,
    QMenu, QToolButton, QWidgetAction
)
from PySide6.QtGui import (
    QColor, QPalette, QGuiApplication, QShortcut,
    QKeySequence, QAction, QIcon, QDesktopServices
)
from PySide6.QtCore import Qt, QTimer, Signal, QUrl, QEvent
from PySide6.QtWidgets import QSizePolicy
import colorsys
import random

def _run_kpsewhich(*args):
    """kpsewhich를 실행해 결과 문자열을 돌려줍니다. 실패하거나 결과가 없으면 None."""
    env = os.environ.copy()
    if platform.system() == "Darwin":
        env["PATH"] = env.get("PATH", "") + ":/Library/TeX/texbin:/usr/local/bin:/opt/homebrew/bin"
    elif platform.system() == "Linux":
        env["PATH"] = env.get("PATH", "") + ":/usr/local/bin:/usr/local/texlive/2026/bin/x86_64-linux"

    # 운영체제가 윈도우일 경우에만 창 숨김 옵션을 적용하기 위한 설정
    kwargs = {}
    if sys.platform == "win32":
        kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

    try:
        result = subprocess.run(
            ['kpsewhich', *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
            timeout=5,
            **kwargs,
            env=env
        )
        return result.stdout.strip() or None
    except subprocess.CalledProcessError:
        # kpsewhich가 실행되었으나 찾지 못한 경우 (exit code 1)
        return None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        # kpsewhich 명령어 자체가 없는 경우 (TeX 미설치 등)
        return None

def get_usercolordef_path():
    # 1. 현재 폴더에서 먼저 찾기
    local_path = os.path.join(os.path.abspath("."), "usercolordef.tex")
    if os.path.exists(local_path):
        return local_path

    # 2. 현재 폴더에 없으면 kpsewhich를 통해 찾기 (없으면 None)
    return _run_kpsewhich('usercolordef.tex')

def recommended_usercolordef_path():
    """권장 위치: $TEXMFHOME/tex/latex/latexcolorpalette/usercolordef.tex (TeX를 못 찾으면 None)"""
    texmfhome = _run_kpsewhich('-var-value', 'TEXMFHOME')
    if not texmfhome:
        return None
    # TEXMFHOME이 여러 경로({a,b} 또는 경로 구분자로 연결)일 수 있어 첫 항목만 사용
    first = texmfhome.strip("{}").split(",")[0].split(os.pathsep)[0]
    return os.path.join(os.path.expanduser(first), "tex", "latex", "latexcolorpalette", "usercolordef.tex")

def _mtime(path):
    """파일 수정 시각(없으면 None)"""
    try:
        return os.stat(path).st_mtime_ns if path else None
    except OSError:
        return None

def _fmt_num(v):
    """0.5 → '0.5', 1.0 → '1', 0.3333333 → '0.3333' (LaTeX 색상 값용)"""
    t = f"{v:.4f}".rstrip("0").rstrip(".")
    return t if t else "0"

def make_definecolor_line(name, color_data):
    """원본 정의 방식(CMYK/RGB/HTML/rgb)을 최대한 살려 \\definecolor 한 줄을 만듭니다."""
    exact = color_data['exact']
    r, g, b = color_data['rgb']
    if exact == 'cmyk':
        model, val = 'cmyk', ",".join(_fmt_num(v) for v in color_data['cmyk'])
    elif exact == 'RGB':
        model, val = 'RGB', f"{to255(r)},{to255(g)},{to255(b)}"
    elif exact == 'HTML':
        model, val = 'HTML', "{:02X}{:02X}{:02X}".format(to255(r), to255(g), to255(b))
    else:  # 'rgb', 'both'
        model, val = 'rgb', ",".join(_fmt_num(v) for v in (r, g, b))
    return f"\\definecolor{{{name}}}{{{model}}}{{{val}}}"

USERCOLORDEF_TEMPLATE = (
    "%%% usercolordef.tex - LaTeX Colors Palette 사용자 정의 색상\n"
    "%%% 한 줄에 하나씩: \\definecolor{이름}{rgb|RGB|HTML|cmyk}{값}\n"
    "%%% 문서에서는 \\input{usercolordef} 로 불러 쓸 수 있습니다.\n"
)

def open_in_system_editor(path):
    """시스템 기본 프로그램으로 파일을 엽니다. 성공 여부를 돌려줍니다."""
    if QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
        return True
    # .tex에 연결된 프로그램이 없을 때의 대비책: 기본 텍스트 편집기
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-t", path])
            return True
        if sys.platform == "win32":
            subprocess.Popen(["notepad", path])
            return True
    except OSError:
        pass
    return False

# --- 1. 전역 색상 변환 함수 ---
def to255(v):
    """0~1 실수를 0~255 정수로 반올림 (int() 절삭 시 1씩 낮게 표시되는 문제 방지)"""
    return max(0, min(255, int(v * 255 + 0.5)))

def rgb_to_cmyk_calc(r, g, b):
    k = 1.0 - max(r, g, b)
    if k == 1.0: return (0.0, 0.0, 0.0, 1.0)
    c = (1.0 - r - k) / (1.0 - k)
    m = (1.0 - g - k) / (1.0 - k)
    y = (1.0 - b - k) / (1.0 - k)
    return (round(c, 3), round(m, 3), round(y, 3), round(k, 3))

def cmyk_to_rgb_calc(c, m, y, k):
    r = (1.0 - c) * (1.0 - k)
    g = (1.0 - m) * (1.0 - k)
    b = (1.0 - y) * (1.0 - k)
    return (round(r, 3), round(g, 3), round(b, 3))

# --- 2. 하드코딩 색상 사전 ---
BASE_COLORS = {
    "red": {'rgb': (1.0, 0.0, 0.0), 'cmyk': (0.0, 1.0, 1.0, 0.0), 'exact': 'both'},
    "green": {'rgb': (0.0, 1.0, 0.0), 'cmyk': (1.0, 0.0, 1.0, 0.0), 'exact': 'both'},
    "blue": {'rgb': (0.0, 0.0, 1.0), 'cmyk': (1.0, 1.0, 0.0, 0.0), 'exact': 'both'},
    "brown": {'rgb': (0.75, 0.5, 0.25), 'cmyk': (0.0, 0.25, 0.5, 0.25), 'exact': 'both'},
    "lime": {'rgb': (0.75, 1.0, 0.0), 'cmyk': (0.25, 0.0, 1.0, 0.0), 'exact': 'both'},
    "orange": {'rgb': (1.0, 0.5, 0.0), 'cmyk': (0.0, 0.5, 1.0, 0.0), 'exact': 'both'},
    "pink": {'rgb': (1.0, 0.75, 0.75), 'cmyk': (0.0, 0.25, 0.25, 0.0), 'exact': 'both'},
    "purple": {'rgb': (0.75, 0.0, 0.25), 'cmyk': (0.0, 0.75, 0.5, 0.25), 'exact': 'both'},
    "teal": {'rgb': (0.0, 0.5, 0.5), 'cmyk': (0.5, 0.0, 0.0, 0.5), 'exact': 'both'},
    "violet": {'rgb': (0.5, 0.0, 0.5), 'cmyk': (0.0, 0.5, 0.0, 0.5), 'exact': 'both'},
    "cyan": {'rgb': (0.0, 1.0, 1.0), 'cmyk': (1.0, 0.0, 0.0, 0.0), 'exact': 'both'},
    "magenta": {'rgb': (1.0, 0.0, 1.0), 'cmyk': (0.0, 1.0, 0.0, 0.0), 'exact': 'both'},
    "yellow": {'rgb': (1.0, 1.0, 0.0), 'cmyk': (0.0, 0.0, 1.0, 0.0), 'exact': 'both'},
    "olive": {'rgb': (0.5, 0.5, 0.0), 'cmyk': (0.0, 0.0, 1.0, 0.5), 'exact': 'both'},
    "black": {'rgb': (0.0, 0.0, 0.0), 'cmyk': (0.0, 0.0, 0.0, 1.0), 'exact': 'both'},
    "darkgray": {'rgb': (0.25, 0.25, 0.25), 'cmyk': (0.0, 0.0, 0.0, 0.75), 'exact': 'both'},
    "gray": {'rgb': (0.5, 0.5, 0.5), 'cmyk': (0.0, 0.0, 0.0, 0.5), 'exact': 'both'},
    "lightgray": {'rgb': (0.75, 0.75, 0.75), 'cmyk': (0.0, 0.0, 0.0, 0.25), 'exact': 'both'},
    "white": {'rgb': (1.0, 1.0, 1.0), 'cmyk': (0.0, 0.0, 0.0, 0.0), 'exact': 'both'}
}

# dvipsnames는 하드코딩하지 않고 dvipsnam.def(원본 이름·대소문자 유지)에서 읽습니다.

# 팔레트 이름 → 검색 결과에 붙는 약어 (표시 순서도 이 순서를 따릅니다)
PALETTE_SHORT_NAMES = {
    "base (xcolor)": "B",
    "dvipsnames (graphicx)": "D",
    "x11names (xcolor)": "X",
    "svgnames (xcolor)": "S",
    "latexcolors": "L",
    "xkcdcolors": "xk",
    "usercolordef (local)": "U",
}

# --- 2-1. 검색 대상 패널 다중 선택 위젯 ---
class PaletteSelector(QToolButton):
    """눌러서 여는 체크박스 목록. 항목을 체크해도 메뉴가 닫히지 않아 여러 패널을 한 번에 고를 수 있습니다.
    아무것도 체크하지 않으면 '현재 콤보박스의 패널만' 검색하는 기본 동작입니다."""
    selectionChanged = Signal()

    def __init__(self, names, parent=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.InstantPopup)
        self._menu = QMenu(self)
        self._checks = {}
        for name in names:
            cb = QCheckBox(f"{name}  [{PALETTE_SHORT_NAMES.get(name, name)}]")
            cb.setStyleSheet("QCheckBox { padding: 3px 12px; }")
            cb.toggled.connect(self._on_toggled)
            act = QWidgetAction(self._menu)
            act.setDefaultWidget(cb)
            self._menu.addAction(act)
            self._checks[name] = cb
        self._menu.addSeparator()
        self._menu.addAction("모두 선택", lambda: self.set_all(True))
        self._menu.addAction("선택 해제 (현재 패널만)", lambda: self.set_all(False))
        self.setMenu(self._menu)
        self._update_text()

    def selected(self):
        return [n for n, cb in self._checks.items() if cb.isChecked()]

    def set_all(self, checked):
        for cb in self._checks.values():
            cb.blockSignals(True)
            cb.setChecked(checked)
            cb.blockSignals(False)
        self._on_toggled()

    def _on_toggled(self, *_):
        self._update_text()
        self.selectionChanged.emit()

    def _update_text(self):
        sel = self.selected()
        if not sel:
            self.setText("검색 대상: 현재 패널")
            self.setToolTip("체크한 패널들만 함께 검색합니다. 아무것도 체크하지 않으면 현재 패널만 검색합니다.")
        elif len(sel) == len(self._checks):
            self.setText("검색 대상: 모든 패널")
            self.setToolTip("\n".join(sel))
        else:
            self.setText("검색 대상: " + ", ".join(PALETTE_SHORT_NAMES.get(n, n) for n in sel))
            self.setToolTip("\n".join(sel))

# --- 3. 커스텀 버튼 위젯 ---
class ColorButton(QPushButton):
    def __init__(self, display_name, actual_name, hexcode, color_data, parent_widget, full_pal_name=""):
        super().__init__(display_name)
        self.display_name = display_name
        self.actual_name = actual_name
        self.hexcode = hexcode
        self.color_data = color_data
        self.parent_widget = parent_widget

        # 창 크기 고정: 버튼의 최소 너비가 이름 길이에 좌우되지 않도록 하고,
        # 넘치는 이름은 resizeEvent에서 '…'으로 줄입니다. (전체 이름은 툴팁으로 확인)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(0, 0)

        # 1. 색상의 밝기(Luminance) 계산
        color = QColor(hexcode)
        r, g, b, _ = color.getRgb()
        luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
        
        # 2. 텍스트 색상 결정
        text_color = "white" if luminance < 0.5 else "black"

        # 3. QPalette 대신 Style Sheet 적용 (macOS 네이티브 스타일 무시하고 강제 적용)
        # macOS에서는 border를 같이 지정해주어야 배경색이 완벽하게 먹힙니다.
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: {hexcode};
                color: {text_color};
                border: 1px solid #a0a0a0;
                border-radius: 4px;
                padding: 4px;
            }}
        """)

        # 툴팁 설정
        if full_pal_name:
            self.setToolTip(f"{actual_name} \n(출처: {full_pal_name})")
        else:
            self.setToolTip(actual_name)

        self.clicked.connect(lambda: self.parent_widget.show_color(
            self.actual_name, self.hexcode, self.color_data, self.display_name.replace('\n', ' ')
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        avail = max(0, self.width() - 14)
        self.setText(self.fontMetrics().elidedText(self.display_name, Qt.ElideRight, avail))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.parent_widget.show_color(
            self.actual_name, self.hexcode, self.color_data, self.display_name.replace('\n', ' ')
        )

# --- 4. 유틸리티 및 파서 함수 ---
def resource_path(relative_path):
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    # 실행 위치(현재 작업 폴더)와 무관하게 이 스크립트가 있는 폴더를 기준으로 합니다.
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), relative_path)

def parse_tex_colors(path):
    colors = {}
    pattern = re.compile(r"\\definecolor\s*\{([^}]+)\}\s*\{(rgb|RGB|HTML|cmyk)\}\s*\{([^}]+)\}")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = pattern.search(line)
                if m:
                    name = m.group(1).strip().replace("’", "'")
                    model = m.group(2)
                    val = m.group(3).strip()
                    try:
                        if model == "rgb":
                            r, g, b = (float(x.strip()) for x in val.split(","))
                            colors[name] = {'rgb': (r,g,b), 'cmyk': rgb_to_cmyk_calc(r,g,b), 'exact': 'rgb'}
                        elif model == "RGB":
                            r, g, b = (float(x.strip())/255.0 for x in val.split(","))
                            colors[name] = {'rgb': (r,g,b), 'cmyk': rgb_to_cmyk_calc(r,g,b), 'exact': 'RGB'}
                        elif model == "HTML":
                            val = val.lstrip("#").strip()
                            r, g, b = int(val[0:2], 16)/255.0, int(val[2:4], 16)/255.0, int(val[4:6], 16)/255.0
                            colors[name] = {'rgb': (r,g,b), 'cmyk': rgb_to_cmyk_calc(r,g,b), 'exact': 'HTML'}
                        elif model == "cmyk":
                            c, m_val, y, k = (float(x.strip()) for x in val.split(","))
                            colors[name] = {'rgb': cmyk_to_rgb_calc(c,m_val,y,k), 'cmyk': (c,m_val,y,k), 'exact': 'cmyk'}
                    except Exception:
                        continue
    except FileNotFoundError:
        pass
    return colors

def parse_def_file(path):
    colors = {}
    # 기존: 마지막이 반드시 ; 이어야 함
    # pattern = re.compile(r"([A-Za-z0-9]+)\s*,\s*([0-9\.]+)\s*,\s*([0-9\.]+)\s*,\s*([0-9\.]+)\s*;")
    # 💡 수정: 마지막이 ; 또는 } 중 하나로 끝나도록 처리
    pattern = re.compile(r"([A-Za-z0-9]+)\s*,\s*([0-9\.]+)\s*,\s*([0-9\.]+)\s*,\s*([0-9\.]+)\s*[;}]")

    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
            for m in pattern.finditer(content):
                name = m.group(1)
                r, g, b = float(m.group(2)), float(m.group(3)), float(m.group(4))
                colors[name] = {'rgb': (r,g,b), 'cmyk': rgb_to_cmyk_calc(r,g,b), 'exact': 'rgb'}
    except FileNotFoundError:
        pass
    return colors

def load_xkcd_palette(path):
    colors = {}
    # xkcdcolors.sty 형식: 앞뒤 공백 무시, "이름,Hex코드;" 형태 추출
    # 예: "    CloudyBlue,ACC2D9;%" -> group(1)="CloudyBlue", group(2)="ACC2D9"
    # pattern = re.compile(r"^\s*([A-Za-z]+),([A-Fa-f0-9]{6});")
    # 💡 수정: 마지막이 ; 또는 } 이면 매칭됨
    pattern = re.compile(r"^\s*([A-Za-z']+),([A-Fa-f0-9]{6})[;}]")

    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = pattern.search(line)
                if m:
                    # 추출한 이름 앞에 'xkcd'를 붙여서 최종 키값으로 사용
                    name = "xkcd" + m.group(1).strip()
                    val = m.group(2).strip()
                    
                    try:
                        r = int(val[0:2], 16) / 255.0
                        g = int(val[2:4], 16) / 255.0
                        b = int(val[4:6], 16) / 255.0
                        
                        colors[name] = {
                            'rgb': (r, g, b),
                            'cmyk': rgb_to_cmyk_calc(r, g, b),
                            'exact': 'HTML'
                        }
                    except Exception:
                        continue
    except FileNotFoundError:
        pass
        
    return colors

def parse_dvips_def(path):
    """dvipsnam.def의 \\DefineNamedColor{named}{Name}{cmyk}{c,m,y,k} 줄을 읽습니다.
    LaTeX 색상 이름은 대소문자를 구분하므로 원본 철자(Apricot 등)를 그대로 씁니다."""
    colors = {}
    pattern = re.compile(r"\\DefineNamedColor\{named\}\{([A-Za-z0-9]+)\}\s*\{cmyk\}\{([^}]+)\}")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = pattern.search(line)
                if m:
                    try:
                        c, mm, y, k = (float(x) for x in m.group(2).split(","))
                    except ValueError:
                        continue
                    colors[m.group(1)] = {'rgb': cmyk_to_rgb_calc(c, mm, y, k),
                                          'cmyk': (c, mm, y, k), 'exact': 'cmyk'}
    except FileNotFoundError:
        pass
    return colors

def load_names(path):
    names = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                name = line.strip(" \n\r\t\ufeff").replace("’", "'")
                if name: names.append(name)
    except FileNotFoundError:
        pass
    return names

# --- 5. 메인 앱 위젯 ---
class LatexColorTabs(QWidget):
    def __init__(self, per_tab=70):
        super().__init__()
        self.setWindowTitle("LaTeX Colors Palette")
        self.per_tab = per_tab
        self.all_palettes = {}  # 모든 패널 데이터를 담는 캐시 공간
        self.current_color = None
        self.current_color_data = None

        layout = QVBoxLayout()
        self.temp_usercolors = {}
        self._user_path = None    # 마지막으로 읽은 usercolordef.tex 경로
        self._user_mtime = None   # 그때의 수정 시각 (창 활성화 때 변경 감지용)

        # 팔레트 선택 콤보박스
        self.combo_box = QComboBox()
        self.combo_box.addItems([
            "base (xcolor)",
            "dvipsnames (graphicx)",
            "x11names (xcolor)",
            "svgnames (xcolor)",
            "latexcolors",
            "xkcdcolors",
            "usercolordef (local)"
        ])
        self.combo_box.currentIndexChanged.connect(self.on_combo_changed)
        layout.addWidget(self.combo_box)

        # 상단 복사 버튼들
        btn_layout = QHBoxLayout()
        self.copy_name_btn = QPushButton("색상 이름 복사")
        self.copy_hex_btn = QPushButton("HEX 값 복사")
        self.copy_rgb_btn = QPushButton("RGB 값 복사")
        self.copy_cmyk_btn = QPushButton("CMYK 값 복사")

        self.copy_name_btn.clicked.connect(self.copy_name)
        self.copy_hex_btn.clicked.connect(self.copy_hex)
        self.copy_rgb_btn.clicked.connect(self.copy_rgb)
        self.copy_cmyk_btn.clicked.connect(self.copy_cmyk)

        btn_layout.addWidget(self.copy_name_btn)
        btn_layout.addWidget(self.copy_hex_btn)
        btn_layout.addWidget(self.copy_rgb_btn)
        btn_layout.addWidget(self.copy_cmyk_btn)

        self.add_user_btn = QPushButton("usercolordef에 추가")
        self.add_user_btn.setToolTip("선택한 색을 usercolordef.tex 끝에 \\definecolor 한 줄로 추가합니다.")
        self.add_user_btn.clicked.connect(self.add_to_usercolordef)
        btn_layout.addWidget(self.add_user_btn)

        # usercolordef 패널을 볼 때만 보이는 편집 버튼
        self.edit_user_btn = QPushButton("usercolordef.tex 편집")
        self.edit_user_btn.setToolTip("시스템 편집기로 usercolordef.tex를 엽니다. 저장 후 F5로 새로고침하세요.")
        self.edit_user_btn.clicked.connect(self.edit_usercolordef)
        self.edit_user_btn.setVisible(False)
        btn_layout.addWidget(self.edit_user_btn)

        self.reload_user_btn = QPushButton("다시 읽기")
        self.reload_user_btn.setToolTip("usercolordef.tex만 다시 읽습니다. (검색 상태는 유지)")
        self.reload_user_btn.clicked.connect(lambda: self.reload_usercolordef())
        self.reload_user_btn.setVisible(False)
        btn_layout.addWidget(self.reload_user_btn)
        layout.addLayout(btn_layout)

        # 검색 영역 (텍스트 + 체크박스)
        search_layout = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("색상명 검색...")
        self.search.textChanged.connect(self.trigger_search)
        search_layout.addWidget(self.search)

        self.palette_selector = PaletteSelector(list(PALETTE_SHORT_NAMES))
        self.palette_selector.selectionChanged.connect(self.trigger_search)
        search_layout.addWidget(self.palette_selector)
        layout.addLayout(search_layout)

        # RGB 검색창
        rgb_layout = QHBoxLayout()
        self.r_input = QLineEdit(); self.r_input.setPlaceholderText("R (0~255)")
        self.g_input = QLineEdit(); self.g_input.setPlaceholderText("G (0~255)")
        self.b_input = QLineEdit(); self.b_input.setPlaceholderText("B (0~255)")

        # 💡 오차 범위 조절 스핀박스 추가
        self.tol_input = QSpinBox()
        self.tol_input.setRange(0, 255) # 0부터 255까지 설정 가능
        self.tol_input.setValue(20)     # 기본값을 20으로 설정
        self.tol_input.setPrefix("오차 ± ")
        self.tol_input.setToolTip("검색 허용 오차 (0 = 정확히 일치)")

        self.rgb_button = QPushButton("RGB 검색")
        self.rgb_button.clicked.connect(self.rgb_search)
        self.rgb_button.setDefault(True)
        self.rgb_button.setAutoDefault(True)

        rgb_layout.addWidget(self.r_input)
        rgb_layout.addWidget(self.g_input)
        rgb_layout.addWidget(self.b_input)
        rgb_layout.addWidget(self.tol_input) # 스핀박스 배치
        rgb_layout.addWidget(self.rgb_button)
        layout.addLayout(rgb_layout)

        # 탭 위젯
        self.tabs = QTabWidget()
        self.tabs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.tabs.setMinimumSize(0, 300)
        layout.addWidget(self.tabs, 1)

        # 정보 + 미리보기 박스
        self.info = QLabel("색상을 클릭하세요")
        self.info.setAlignment(Qt.AlignCenter)
        self.info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.info.setFixedHeight(self.info.fontMetrics().lineSpacing() * 2 + 8)
        layout.addWidget(self.info)

        self.preview = QFrame()
        self.preview.setFixedHeight(100)
        self.preview.setFrameShape(QFrame.Box)
        layout.addWidget(self.preview)

        self.setLayout(layout)

        # # 💡 [추가] F9 단축키 설정 (현재 위젯 어디서든 작동)
        # self.shortcut_f4 = QShortcut(QKeySequence("F4"), self)
        # self.shortcut_f4.activated.connect(self.fill_and_search_rgb)

        # 상태바 기본 메시지
        self.default_status_msg = "단축키 - F4: 유사 색상 | F8: 보색 검색 | F5: 검색 초기화"
        self.status = QLabel(self.default_status_msg)
        self.status.setAlignment(Qt.AlignLeft)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout.addWidget(self.status)

        # F4: 유사 색상 검색
        self.shortcut_f4 = QShortcut(QKeySequence("F4"), self)
        self.shortcut_f4.activated.connect(self.fill_and_search_rgb)

        # F5 & Ctrl+R: 앱 초기화 (기존에 만들어두신 reset_app 연결)
        self.shortcut_f5 = QShortcut(QKeySequence("F5"), self)
        self.shortcut_f5.activated.connect(self.reset_app)

        # F8: 보색 검색
        self.shortcut_f8 = QShortcut(QKeySequence("F8"), self)
        self.shortcut_f8.activated.connect(self.fill_and_search_complementary)

        self.shortcut_ctrl_r = QShortcut(QKeySequence("Ctrl+R"), self)
        self.shortcut_ctrl_r.activated.connect(self.reset_app)

        # 앱 시작: 모든 파일 읽고 초기화
        self.load_all_palettes()
        self.on_combo_changed()

    def contextMenuEvent(self, event):
        menu = QMenu(self)

        copy_name_action = QAction("색상 이름 복사", self)
        copy_hex_action = QAction("HEX 복사", self)
        copy_rgb_action = QAction("RGB 복사", self)
        copy_cmyk_action = QAction("CMYK 복사", self)

        copy_name_action.triggered.connect(self.copy_name)
        copy_hex_action.triggered.connect(self.copy_hex)
        copy_rgb_action.triggered.connect(self.copy_rgb)
        copy_cmyk_action.triggered.connect(self.copy_cmyk)

        menu.addAction(copy_name_action)
        menu.addAction(copy_hex_action)
        menu.addAction(copy_rgb_action)
        menu.addAction(copy_cmyk_action)

        menu.addSeparator()
        menu.addAction("usercolordef에 추가", self.add_to_usercolordef)
        if self.is_user_panel_open():
            menu.addAction("usercolordef.tex 편집 (시스템 편집기)", self.edit_usercolordef)
            menu.addAction("usercolordef.tex 다시 읽기", self.reload_usercolordef)

        menu.exec(event.globalPos())


    def load_all_palettes(self):
        """앱 구동 시 6개의 파일을 모두 읽어서 캐싱합니다. (정렬 순서 보장)"""
        self.all_palettes.clear()
        
        # 1. base, dvips, x11, svg는 알파벳순으로 정렬하여 저장
        self.all_palettes["base (xcolor)"] = dict(sorted(BASE_COLORS.items()))
        self.all_palettes["dvipsnames (graphicx)"] = dict(sorted(parse_dvips_def(resource_path("dvipsnam.def")).items(), key=lambda kv: kv[0].lower()))
        self.all_palettes["x11names (xcolor)"] = dict(sorted(parse_def_file(resource_path("x11nam.def")).items()))
        self.all_palettes["svgnames (xcolor)"] = dict(sorted(parse_def_file(resource_path("svgnam.def")).items()))

        # --- xkcdcolors 인기 순위 적용 로직 추가 ---
        xkcd_colors_data = load_xkcd_palette(resource_path("xkcdcolors.sty"))
        xkcd_names = load_names(resource_path("xkcd_popular.txt")) # 만들어둔 txt 읽기
        
        if xkcd_names:
            ordered_xkcd = {}
            for n in xkcd_names:
                # 1. 양옆의 공백, 줄바꿈, 쉼표(,)를 모두 제거
                clean_name = n.strip(" ,\n\r")
                
                # 2. 만약 txt 파일에 xkcd를 빼먹고 썼더라도 자동으로 붙여줌
                if not clean_name.startswith("xkcd"):
                    clean_name = "xkcd" + clean_name
                    
                # 3. 딕셔너리 키와 완벽하게 일치하는지 확인 후 삽입
                if clean_name in xkcd_colors_data:
                    ordered_xkcd[clean_name] = xkcd_colors_data[clean_name]
                    
            # 누락된 색상 뒤에 붙이기 (안전장치)
            for k, v in sorted(xkcd_colors_data.items()):
                if k not in ordered_xkcd: 
                    ordered_xkcd[k] = v
                    
            self.all_palettes["xkcdcolors"] = ordered_xkcd
        # -------------------------------------------

        # 2. latexcolors는 반드시 txt 파일(매뉴얼)의 순서를 우선하여 저장
        ltx_colors = parse_tex_colors(resource_path("latexcolors.sty"))
        ltx_names = load_names(resource_path("latexcolorsnames.txt"))
        if ltx_names:
            ordered_ltx = {}
            # txt 파일 순서대로 먼저 딕셔너리에 삽입
            for n in ltx_names:
                if n in ltx_colors:
                    ordered_ltx[n] = ltx_colors[n]
            # txt에 누락된 색상이 있다면 알파벳순으로 뒤에 추가 (안전장치)
            for k, v in sorted(ltx_colors.items()):
                if k not in ordered_ltx: 
                    ordered_ltx[k] = v
            self.all_palettes["latexcolors"] = ordered_ltx
        else:
            self.all_palettes["latexcolors"] = dict(sorted(ltx_colors.items()))

        # 3. 로컬 파일도 알파벳순 저장
        local_path = get_usercolordef_path()
        self._user_path = local_path
        self._user_mtime = _mtime(local_path)
        
        if local_path:
            self.all_palettes["usercolordef (local)"] = dict(sorted(parse_tex_colors(local_path).items()))
        else:
            # 파일을 찾지 못했을 때 앱이 튕기지 않도록 빈 딕셔너리로 초기화
            self.all_palettes["usercolordef (local)"] = {}
            print("안내: usercolordef.tex 파일을 찾을 수 없어 로컬 팔레트를 비워둡니다.")

        self.show_status("모든 팔레트 로드 완료")

    def reload_usercolordef(self):
        """usercolordef.tex만 다시 읽습니다. 검색어·선택 패널·선택한 색은 그대로 둡니다.
        앱에서 임시로 추가한 색(temp_usercolors)은 유지하되, 파일에 같은 이름이 있으면 파일 쪽을 씁니다."""
        path = get_usercolordef_path()
        file_colors = parse_tex_colors(path) if path else {}
        merged = {**self.temp_usercolors, **file_colors}
        self.all_palettes["usercolordef (local)"] = dict(sorted(merged.items()))
        self._user_path = path
        self._user_mtime = _mtime(path)

        # 지금 화면에 이 패널이 보이는 경우에만 목록을 갱신 (다른 패널 보는 중이면 탭 위치를 건드리지 않음)
        if self.is_user_panel_open() or "usercolordef (local)" in self.palette_selector.selected():
            self.trigger_search()
        if path:
            self.show_status(f"usercolordef.tex를 다시 읽었습니다: 색상 {len(merged)}개")
        else:
            self.show_status("usercolordef.tex를 찾을 수 없습니다.")

    def check_usercolordef_changed(self):
        """창이 다시 활성화될 때 호출: 마지막으로 읽은 파일의 수정 시각이 바뀌었으면 다시 읽습니다."""
        if self._user_path is None:
            return
        if _mtime(self._user_path) != self._user_mtime:
            self.reload_usercolordef()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.check_usercolordef_changed()

    def is_user_panel_open(self):
        return self.combo_box.currentText() == "usercolordef (local)"

    def _ensure_usercolordef_file(self):
        """usercolordef.tex 경로를 돌려줍니다. 없으면 권장 위치에 새로 만들지 묻고, 취소/실패하면 None."""
        path = get_usercolordef_path()
        if path:
            return path
        target = recommended_usercolordef_path()
        if not target:
            QMessageBox.warning(
                self, "usercolordef.tex 없음",
                "usercolordef.tex를 찾을 수 없고, TeX 배포판(kpsewhich)도 찾지 못해 "
                "권장 위치를 정할 수 없습니다.\n\n"
                "앱을 실행하는 폴더에 usercolordef.tex를 만들어 두세요."
            )
            return None
        answer = QMessageBox.question(
            self, "usercolordef.tex 만들기",
            "usercolordef.tex 파일이 없습니다.\n권장 위치에 새로 만들까요?\n\n" + target,
            QMessageBox.Yes | QMessageBox.No
        )
        if answer != QMessageBox.Yes:
            return None
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(USERCOLORDEF_TEMPLATE)
        except OSError as e:
            QMessageBox.warning(self, "파일 만들기 실패", f"{target}\n\n{e}")
            return None
        return target

    def edit_usercolordef(self):
        """usercolordef.tex를 시스템 편집기로 엽니다. 파일이 없으면 권장 위치에 새로 만들지 묻습니다."""
        existed = bool(get_usercolordef_path())
        path = self._ensure_usercolordef_file()
        if not path:
            return
        if not existed:
            self.reload_usercolordef()

        if open_in_system_editor(path):
            self.show_status(f"편집기로 열었습니다: {path}  (저장 후 창을 다시 클릭하면 반영됩니다)")
        else:
            QMessageBox.warning(self, "열기 실패", f"편집기로 열지 못했습니다.\n\n{path}")

    def add_to_usercolordef(self):
        """선택한 색(어느 패널이든)을 usercolordef.tex 끝에 \\definecolor 한 줄로 추가합니다."""
        if not self.current_color or not self.current_color_data:
            self.show_status("먼저 추가할 색을 클릭해주세요.")
            return
        actual_name = self.current_color[0]
        data = self.current_color_data

        # 이름 입력: LaTeX 색상 이름으로 쓸 수 없는 문자·이미 있는 이름은 다시 묻습니다.
        existing = {n.lower() for n in self.all_palettes.get("usercolordef (local)", {})}
        name = actual_name
        while True:
            name, ok = QInputDialog.getText(
                self, "usercolordef에 추가",
                f"저장할 색상 이름:\n{make_definecolor_line('…', data)}", text=name
            )
            name = name.strip()
            if not ok or not name:
                return
            if re.search(r"[\s{}%,\\#$&~^]", name):
                QMessageBox.warning(self, "이름 오류", "공백과 { } % , \\ # $ & ~ ^ 는 이름에 쓸 수 없습니다.")
            elif name.lower() in existing:
                QMessageBox.warning(self, "이름 중복", f"'{name}' 이름이 usercolordef에 이미 있습니다. 다른 이름을 입력하세요.")
            else:
                break

        path = self._ensure_usercolordef_file()
        if not path:
            return
        line = make_definecolor_line(name, data)
        try:
            with open(path, "a+", encoding="utf-8", newline="") as f:
                f.seek(0, os.SEEK_END)
                needs_nl = f.tell() > 0
                if needs_nl:
                    f.seek(f.tell() - 1)
                    needs_nl = f.read(1) not in ("\n", "\r")
                    f.seek(0, os.SEEK_END)
                f.write(("\n" if needs_nl else "") + line + "\n")
        except OSError as e:
            QMessageBox.warning(self, "저장 실패", f"{path}\n\n{e}")
            return

        self.reload_usercolordef()
        self.show_status(f"추가했습니다: {line}  → {path}")

    def on_combo_changed(self):
        self.edit_user_btn.setVisible(self.is_user_panel_open())
        self.reload_user_btn.setVisible(self.is_user_panel_open())
        # 콤보박스가 변경되면 기존 검색어를 바탕으로 다시 필터링합니다.
        self.trigger_search()

    def populate_tabs(self, items):
        """
        items: (화면표시이름, 실제색상이름, color_data, 원본패널이름) 형태의 튜플 리스트
        """
        self.tabs.clear()
        for i in range(0, len(items), self.per_tab):
            chunk = items[i:i+self.per_tab]
            tab = QWidget()
            grid = QGridLayout()
            row, col = 0, 0
            
            # 언패킹에 pal_name 추가
            for display_name, actual_name, color_data, pal_name in chunk:
                r, g, b = color_data['rgb']
                hexcode = "#{:02X}{:02X}{:02X}".format(to255(r), to255(g), to255(b))
                
                # 버튼 생성 시 pal_name도 같이 넘겨줌
                btn = ColorButton(display_name, actual_name, hexcode, color_data, self, pal_name)
                grid.addWidget(btn, row, col)
                
                col += 1
                if col > 6:
                    col = 0
                    row += 1
                    
            # 항상 7열 x 10행을 균등 분할 (결과가 적어도 버튼 크기가 변하지 않음)
            for c in range(7):
                grid.setColumnStretch(c, 1)
            for r in range(-(-self.per_tab // 7)):
                grid.setRowStretch(r, 1)
            tab.setLayout(grid)
            self.tabs.addTab(tab, f"Page {i//self.per_tab + 1}")

    def show_color(self, actual_name, hexcode, color_data, display_name):
        r, g, b = color_data['rgb']
        # 0.0이나 1.0처럼 정수로 딱 떨어지면 int로 변환
        c, m, y, k = [int(v) if v == int(v) else round(v, 4) for v in color_data['cmyk']]
        
        exact = color_data['exact']
        r_i, g_i, b_i = to255(r), to255(g), to255(b)

        # 출처 문자열 설정
        if exact == "cmyk": source_txt = "[원본: CMYK]"
        elif exact == "both": source_txt = "[원본: 혼합정의(RGB/CMYK)]"
        else: source_txt = f"[원본: {exact.upper()}] (CMYK 근사변환값)"

        # 💡 1. 맨 앞에 "xkcd"가 있으면 잘라내기 (4글자 슬라이싱)
        clean_display = display_name[4:] if display_name.startswith("xkcd") else display_name

        # 💡 2. <b> 태그를 써서 두껍게 만들고, HTML 모드에 맞춰 \n 대신 <br> 사용
        self.info.setText(
            f"<b>{clean_display}</b>: {hexcode} → {{{actual_name}}} {source_txt}<br>"
            f"RGB=({r_i},{g_i},{b_i})  CMYK=({c},{m},{y},{k})"
        )
        
        pal = self.preview.palette()
        pal.setColor(QPalette.Window, QColor(hexcode))
        self.preview.setPalette(pal)
        self.preview.setAutoFillBackground(True)
        
        # 복사 기능을 위해 actual_name 과 원본 값을 상태로 저장
        self.current_color = (actual_name, (r_i, g_i, b_i), (c, m, y, k))
        self.current_color_data = color_data  # 원본 정의 방식 포함 (usercolordef에 추가할 때 사용)

    def copy_name(self):
        if self.current_color:
            name = self.current_color[0]
            QGuiApplication.clipboard().setText(f"{name}")
            self.show_status(f"색상 이름 복사: {name}")

    def copy_hex(self):
        # '#' 없이 복사: \\definecolor{이름}{HTML}{RRGGBB} 에 바로 붙여넣을 수 있습니다.
        if self.current_color:
            r, g, b = self.current_color[1]
            hex_str = "{:02X}{:02X}{:02X}".format(r, g, b)
            QGuiApplication.clipboard().setText(hex_str)
            self.show_status(f"HEX 값 복사 완료: {hex_str}")

    def copy_rgb(self):
        if self.current_color:
            r, g, b = self.current_color[1]
            rgb_str = f"{r},{g},{b}"
            QGuiApplication.clipboard().setText(rgb_str)
            self.show_status(f"RGB 값 복사 완료: {rgb_str}")

    def copy_cmyk(self):
        if self.current_color:
            c, m, y, k = self.current_color[2]
            cmyk_str = f"{c},{m},{y},{k}"
            QGuiApplication.clipboard().setText(cmyk_str)
            self.show_status(f"CMYK 값 복사 완료: {cmyk_str}")
            
    def trigger_search(self):
        raw_text = self.search.text().strip()
        
        # 💡 "정확히 일치" 모드 확인: 양끝이 따옴표(" 또는 ')로 감싸져 있는지 검사
        is_exact_match = False
        if (raw_text.startswith('"') and raw_text.endswith('"') and len(raw_text) >= 2) or \
           (raw_text.startswith("'") and raw_text.endswith("'") and len(raw_text) >= 2):
            is_exact_match = True
            # 따옴표를 벗겨낸 알맹이만 추출하여 특수기호 제거
            search_query = re.sub(r'[^a-z0-9]', '', raw_text[1:-1].lower())
        else:
            # 일반 검색: 특수기호 제거
            search_query = re.sub(r'[^a-z0-9]', '', raw_text.lower())
            
        # 체크한 패널이 있으면 그 패널들만, 없으면 콤보박스의 현재 패널만 검색
        selected = self.palette_selector.selected()
        is_global = bool(selected)
        results = []

        SHORT_NAMES = PALETTE_SHORT_NAMES

        if is_global:
            for pal_name in selected:
                pal_data = self.all_palettes.get(pal_name, {})
                short_pal = SHORT_NAMES.get(pal_name, "misc")
                for c_name, c_data in pal_data.items():
                    # 💡 수정된 부분: 비교를 위해 c_name을 소문자로 먼저 바꾼 뒤 특수기호 제거
                    clean_name = re.sub(r'[^a-z0-9]', '', c_name.lower())
                    
                    # 💡 매칭 조건 분기
                    if is_exact_match:
                        match = (search_query == clean_name) # 글자가 완벽하게 똑같을 때만
                    else:
                        match = (search_query in clean_name) # 일부만 포함되어도
                        
                    if match:
                        display_name = f"{c_name} [{short_pal}]"
                        # 결과 리스트에는 대소문자가 유지된 원본 c_name을 그대로 담습니다.
                        results.append((display_name, c_name, c_data, pal_name))
        else:
            pal_name = self.combo_box.currentText()
            pal_data = self.all_palettes.get(pal_name, {})
            for c_name, c_data in pal_data.items():
                # 💡 수정된 부분: 여기도 마찬가지로 적용
                clean_name = re.sub(r'[^a-z0-9]', '', c_name.lower())
                
                # 💡 매칭 조건 분기
                if is_exact_match:
                    match = (search_query == clean_name)
                else:
                    match = (search_query in clean_name)
                    
                if match:
                    # 여기도 대소문자가 유지된 원본 c_name을 넘깁니다.
                    results.append((c_name, c_name, c_data, pal_name))

        # 💡 전체 검색일 때만 알파벳순으로 섞어서 정렬하고,
        # 단일 패널일 때는 딕셔너리의 고유 순서(latexcolors는 매뉴얼 순서)를 그대로 유지!
        # 같은 이름(대소문자만 다른 경우 포함)이 인접하도록 정렬 → 패널별 정의 비교가 쉬움
        if is_global:
            results.sort(key=lambda x: (x[1].lower(), x[1]))

        self.populate_tabs(results)

        if search_query:
            match_type = "(정확히 일치)" if is_exact_match else ""
            self.show_status(f"검색 결과: {len(results)}개 색상 {match_type}")
        elif is_global and not search_query:
            self.show_status(f"전체 패널 색상: {len(results)}개 (알파벳순)")

    def rgb_search(self):
        try:
            r_text = self.r_input.text().strip()
            g_text = self.g_input.text().strip()
            b_text = self.b_input.text().strip()

            # 입력값이 모두 있는지 확인 (새 색상 추가 로직 제어용)
            is_complete_rgb = bool(r_text and g_text and b_text)

            # UI에서 설정한 기본 오차값
            base_tol = self.tol_input.value()

            # R 채널 처리
            if r_text:
                r = int(r_text)
                tol_r = base_tol
            else:
                r = 127
                tol_r = 128

            # G 채널 처리
            if g_text:
                g = int(g_text)
                tol_g = base_tol
            else:
                g = 127
                tol_g = 128

            # B 채널 처리
            if b_text:
                b = int(b_text)
                tol_b = base_tol
            else:
                b = 127
                tol_b = 128

        except ValueError:
            QMessageBox.warning(self, "입력 오류", "RGB 값은 0~255 범위의 정수로 입력하세요")
            return

        if any(not (0 <= v <= 255) for v, t in ((r, r_text), (g, g_text), (b, b_text)) if t):
            QMessageBox.warning(self, "입력 오류", "RGB 값은 0~255 범위의 정수로 입력하세요")
            return

        # 오차 범위 (0~1 스케일로 변환)
        tol_r_scale = tol_r / 255.0
        tol_g_scale = tol_g / 255.0
        tol_b_scale = tol_b / 255.0

        selected = self.palette_selector.selected()
        is_global = bool(selected)
        results = []

        if is_global:
            search_target = {n: self.all_palettes.get(n, {}) for n in selected}
        else:
            search_target = {self.combo_box.currentText(): self.all_palettes.get(self.combo_box.currentText(), {})}

        SHORT_NAMES = PALETTE_SHORT_NAMES

        # 기준 RGB → HSV 변환 (빈 값은 자동으로 127로 계산되어 중앙값을 기준으로 정렬됨)
        base_h, base_s, base_v = colorsys.rgb_to_hsv(r/255.0, g/255.0, b/255.0)

        for pal_name, pal_data in search_target.items():
            short_pal = SHORT_NAMES.get(pal_name, "misc")
            for c_name, c_data in pal_data.items():
                cr, cg, cb = c_data['rgb']  # 0~1 범위
                h, s, v = colorsys.rgb_to_hsv(cr, cg, cb)

                match = True
                
                # R 매칭: 원래 값이 0인지 확인하기 위해 r_text 사용
                if r_text == '0' and to255(cr) != 0:
                    match = False
                elif r_text != '0' and not ((r/255.0) - tol_r_scale <= cr <= (r/255.0) + tol_r_scale):
                    match = False
                
                # G 매칭
                if g_text == '0' and to255(cg) != 0:
                    match = False
                elif g_text != '0' and not ((g/255.0) - tol_g_scale <= cg <= (g/255.0) + tol_g_scale):
                    match = False
                
                # B 매칭
                if b_text == '0' and to255(cb) != 0:
                    match = False
                elif b_text != '0' and not ((b/255.0) - tol_b_scale <= cb <= (b/255.0) + tol_b_scale):
                    match = False

                if match:
                    display_name = f"{c_name} [{short_pal}]" if is_global else c_name
                    dh = abs(base_h - h)
                    dh = min(dh, 1.0 - dh)
                    dist = ((dh)**2 + (base_s - s)**2 + (base_v - v)**2) ** 0.5
                    results.append((display_name, c_name, c_data, pal_name, dist))

        if results:
            results.sort(key=lambda x: x[4])
            if is_global:
                results.sort(key=lambda x: (x[4], x[1]))

            self.populate_tabs([(d, c, data, p) for d, c, data, p, _ in results])
            self.show_status(f"HSB 검색 결과: {len(results)}개 색상 (가장 가까운 색: {results[0][0]})")
        
        else:
            # 모든 값이 입력되었을 때만 새 색상 추가 팝업 표시
            if is_complete_rgb:
                hexcode = "#{:02X}{:02X}{:02X}".format(r, g, b)

                msg = QMessageBox(self)
                msg.setWindowTitle("검색 결과 없음")
                msg.setText(
                    f"조건에 맞는 색상이 없습니다.\n"
                    f"입력한 RGB({r},{g},{b}) 샘플을 확인하세요.\n\n"
                    "이 색상을 usercolordef에 추가하시겠습니까?"
                )
                msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
                # 이모지나 다른 UI 디자인 지침이 있다면 여기서 아이콘을 제거하고 이모지로 텍스트를 대체할 수도 있습니다.
                msg.setIcon(QMessageBox.Information)

                preview = QLabel()
                preview.setFixedSize(100, 50)
                preview.setStyleSheet(f"background-color: {hexcode}; border: 1px solid black;")
                msg.layout().addWidget(preview, 1, 1)

                if msg.exec() == QMessageBox.Yes:
                    default_name = f"usercolor{random.randint(100,999)}"
                    name, ok = QInputDialog.getText(
                        self, "색상 이름 지정", "그림 이름을 정해주세요:", text=default_name
                    )
                    if ok and name:
                        # 1. CMYK 근사값 계산 (0~1 범위로 정규화하여 전달)
                        cmyk_vals = rgb_to_cmyk_calc(r/255.0, g/255.0, b/255.0)
                        
                        # 2. LaTeX 정의문 생성
                        define_str = f"\\definecolor{{{name}}}{{RGB}}{{{r},{g},{b}}}"
                        QApplication.clipboard().setText(define_str)

                        # 3. 내부 dict에 추가 (계산된 cmyk_vals 적용)
                        color_entry = {
                            "rgb": (r/255.0, g/255.0, b/255.0),
                            "cmyk": cmyk_vals,
                            "exact": "rgb"
                        }

                        if "usercolordef (local)" not in self.all_palettes:
                            self.all_palettes["usercolordef (local)"] = {}

                        self.all_palettes["usercolordef (local)"][name] = color_entry
                        self.temp_usercolors[name] = color_entry

                        QMessageBox.information(
                            self, "색상 추가",
                            f"{define_str}\n\n"
                            "복사됨. usercolordef.tex에 붙여넣기 하세요."
                        )
            else:
                QMessageBox.information(self, "검색 결과 없음", "조건에 맞는 색상이 없습니다")

    def show_status(self, message):
        self.status.setText(message)
        # 3초(3000ms) 뒤에 빈 칸이 아니라 '기본 단축키 안내'로 복구
        QTimer.singleShot(3500, lambda: self.status.setText(self.default_status_msg))

    def reset_app(self):
        # F5 입력 시 로컬 파일을 포함하여 데이터를 다시 처음부터 읽어옵니다.
        self.load_all_palettes()

        # 임시 색상 다시 반영
        if "usercolordef (local)" not in self.all_palettes:
            self.all_palettes["usercolordef (local)"] = {}
        self.all_palettes["usercolordef (local)"].update(self.temp_usercolors)

        # UI 초기화
        self.search.clear()
        self.r_input.clear()
        self.g_input.clear()
        self.b_input.clear()
        self.info.setText("색상을 클릭하세요")
        self.preview.setAutoFillBackground(False)
        self.current_color = None
        self.current_color_data = None
        self.palette_selector.set_all(False)

        self.trigger_search()
        self.show_status("팔레트를 새로고침하고 초기화했습니다.")
        
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_PageDown:
            idx = self.tabs.currentIndex()
            if idx < self.tabs.count() - 1:
                self.tabs.setCurrentIndex(idx + 1)
        elif event.key() == Qt.Key_PageUp:
            idx = self.tabs.currentIndex()
            if idx > 0:
                self.tabs.setCurrentIndex(idx - 1)
        else:
            super().keyPressEvent(event)

    def fill_and_search_rgb(self):
        # 1. 선택된 색상이 없으면 무시
        if not self.current_color:
            self.show_status("먼저 기준이 될 색상을 클릭해주세요.")
            return

        # 2. current_color에서 RGB 값 추출
        # self.current_color 형태: (actual_name, (r, g, b), (c, m, y, k))
        _, rgb_tuple, _ = self.current_color
        r, g, b = rgb_tuple

        # 3. RGB 검색창 필드에 값 입력
        self.r_input.setText(str(r))
        self.g_input.setText(str(g))
        self.b_input.setText(str(b))

        # 4. 전체 패널 검색 체크박스를 켜주면 더 유용할 수 있습니다 (선택 사항)
        self.palette_selector.set_all(True)

        # 5. 기존에 만들어두신 RGB 검색 함수(rgb_search) 강제 호출
        self.rgb_search()
        
        self.show_status(f"선택한 색상({r},{g},{b}) 기준으로 비슷한 색상을 검색합니다.")

    def fill_and_search_complementary(self):
        # 1. 선택된 색상이 없으면 안내 후 종료
        if not self.current_color:
            self.show_status("먼저 기준이 될 색상을 클릭해주세요.")
            return

        # 2. current_color에서 RGB 값 추출
        # self.current_color 형태: (actual_name, (r, g, b), (c, m, y, k))
        _, rgb_tuple, _ = self.current_color
        r, g, b = rgb_tuple

        # 💡 3. 보색 계산 (255 - 원래 색상값)
        comp_r = 255 - r
        comp_g = 255 - g
        comp_b = 255 - b

        # 4. RGB 검색창 필드에 보색 값 입력
        self.r_input.setText(str(comp_r))
        self.g_input.setText(str(comp_g))
        self.b_input.setText(str(comp_b))

        # 5. 보색은 보통 다른 팔레트에 있을 확률이 높으므로 전체 패널 검색 활성화
        self.palette_selector.set_all(True)

        # 6. RGB 검색 함수 실행
        self.rgb_search()
        
        # 7. 상태바에 현재 무슨 기준으로 검색했는지 명시
        self.show_status(f"선택한 색상의 보색({comp_r},{comp_g},{comp_b}) 기준으로 검색합니다.")

if __name__ == "__main__":
    app = QApplication(sys.argv)

    # Windows는 .ico, 그 외(Linux/macOS)는 .png를 창 아이콘으로 사용
    icon_name = "latexcolorpalette.ico" if sys.platform == "win32" else "latexcolorpalette.png"
    app.setWindowIcon(QIcon(resource_path(icon_name)))

    window = LatexColorTabs(per_tab=70)
    window.resize(1000, 700)
    window.show()
    sys.exit(app.exec())
