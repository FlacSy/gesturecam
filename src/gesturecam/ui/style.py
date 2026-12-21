"""Dark theme. One accent colour, rounded controls, no decoration that competes with the video."""

ACCENT = "#7c5cff"
BG = "#121217"
PANEL = "#1b1b22"
RAISED = "#24242d"
BORDER = "#30303b"
TEXT = "#ececf1"
MUTED = "#9a9aa8"
DANGER = "#ff5c6c"
OK = "#3ecf8e"

QSS = f"""
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#panel, QScrollArea#panel > QWidget > QWidget {{ background: {PANEL}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#title {{ font-size: 15px; font-weight: 600; }}
QLabel#section {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px;
                  padding-top: 14px; }}
QLabel#banner {{ background: rgba(255, 92, 108, 0.12); border: 1px solid {DANGER}; border-radius: 8px;
                 padding: 8px 10px; }}
QLabel#toast {{ background: rgba(18, 18, 23, 0.85); border-radius: 14px; padding: 6px 14px;
                font-size: 18px; }}

QPushButton {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#chip {{ border-radius: 14px; padding: 5px 12px; }}
QPushButton#tile {{ padding: 10px 6px; font-size: 12px; text-align: center; }}
QPushButton#segment {{ border-radius: 0; padding: 6px 14px; }}
QPushButton#segmentFirst {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 6px 14px; }}
QPushButton#segmentLast {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 6px 14px; }}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {RAISED}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 5px 8px; min-height: 18px; }}
QComboBox:hover, QLineEdit:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT}; outline: 0; }}
QComboBox::drop-down {{ border: none; width: 18px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 34px; height: 18px; border-radius: 9px; background: {BORDER}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0;
    border-radius: 7px; }}

QTabWidget::pane {{ border: none; background: {PANEL}; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 10px 14px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QListWidget {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 8px; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""
