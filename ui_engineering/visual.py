"""Quiet, high contrast chrome for a native Windows engineering viewer."""

STYLE = """
QWidget{font:13px "Segoe UI","Microsoft YaHei UI";color:#243747;}
QMainWindow,QWidget#paper,QWidget#status,QWidget#plotbar,QWidget#transport{background:#f4f6f8;}
QWidget#nav{background:#ffffff;}
QWidget#tools{background:#f3f6f8;}
QLabel#brand{font-size:13px;color:#162e3e;padding:0 4px;}
QLabel#heading{font-weight:600;font-size:13px;color:#263d4c;padding:0 3px;}
QLabel#muted{color:#485e6b;font-size:12px;padding:0 2px;}
QLabel#foot,QLabel#coords{color:#415867;font-size:11px;padding:0 9px;}
QLabel#coords{font-size:12px;color:#244656;}
QLabel#mode{color:#126b68;font-size:11px;padding:0 7px;}
QPushButton{padding:2px 7px;color:#293d4d;border:0;background:transparent;border-radius:5px;min-height:19px;}
QPushButton:hover{background:#e4eaee;color:#0e3445;}
QPushButton:pressed{background:#d0e0e5;}
QPushButton:checked{color:#00655f;background:#d8efec;}
QPushButton:checked:hover{background:#c8e7e4;}
QPushButton:disabled{color:#73858f;}
QPushButton:focus{outline:none;}
QPushButton#stage{padding:0px 14px;color:#465867;border-radius:0px;border-bottom:2px solid transparent;}
QPushButton#stage:hover{background:#f1f6f6;color:#155b5a;}
QPushButton#stage:checked{color:#006963;background:#f3fbfa;border-bottom:2px solid #00867f;}
QPushButton#top,QPushButton#eye,QPushButton#rowAction{padding:2px 5px;}
QPushButton#top:checked{background:transparent;}
QPushButton#top:hover{background:#eaf1f3;}
QPushButton#focus{padding:2px 7px;font-size:12px;color:#263f50;}
QPushButton#focus:checked{color:#005d59;}
QToolTip{color:#f5fafc;background:#213747;padding:5px 8px;border:0;}
QComboBox{background:#ffffff;border:1px solid #e1e7eb;border-radius:5px;min-height:19px;padding:1px 6px;color:#243e4f;font-size:12px;}
QComboBox::drop-down{border:0;width:19px;}
QComboBox:hover,QComboBox:focus{background:#edf7f7;border-color:#aacfcf;}
QComboBox#switcher{background:#f1f4f6;border:1px solid #f1f4f6;color:#263e4d;padding:1px 7px;}
QComboBox#switcher:hover{background:#e6edef;}
QComboBox#option{background:#e9eff2;border:0;min-height:20px;border-radius:5px;padding:1px 6px;}
QComboBox#option:hover{background:#d9eaea;}
QAbstractItemView{outline:none;background:#fff;selection-background-color:#dcefeb;selection-color:#075e5a;}
QTreeWidget#objects,QTreeWidget#inspector{background:#f4f6f8;border:0;outline:none;show-decoration-selected:1;}
QTreeWidget#inspector{font-size:12px;}
QTreeWidget#objects{font-size:12px;}
QTreeWidget#objects::item{border:0;padding:0 1px;}
QTreeWidget#objects::item:hover:!selected{background:#e7edf1;}
QTreeWidget#objects::item:selected{color:#005953;background:#d8eeeb;}
QWidget#docktitle{background:#f4f6f8;}
QLineEdit#filter{margin:3px 9px 6px 9px;border:1px solid #e8edf0;border-radius:5px;min-height:20px;padding:1px 4px;background:#e9eef2;color:#263f4f;font-size:12px;}
QLineEdit#filter:focus{background:#fff;border-color:#7bb8b6;}
QWidget#heads,QWidget#readout{background:#202f3d;}
QLabel#canvas{color:#edf3f7;font-size:12px;background:transparent;padding:0 6px;}
QLabel#stat{font-family:"Consolas","Microsoft YaHei UI";color:#91ece1;font-size:13px;padding:0 9px;}
QPushButton#case{color:#d9e4ec;font-size:12px;padding:1px 8px;min-height:18px;border-radius:4px;}
QPushButton#case:checked{color:#dffffa;background:#16635f;}
QPushButton#case:hover{background:#384f60;color:#fff;}
QWidget#cutbar{background:#e4efef;border-radius:5px;}
QWidget#cutbar QPushButton{font-size:12px;padding:1px 5px;color:#175760;}
QWidget#cutbar QComboBox{background:transparent;border:0;color:#005f5d;}
QWidget#plotbar{background:#f5f7f9;border-top:1px solid #e3e9ed;}
QPushButton#tab{border-radius:0;border-bottom:2px solid transparent;color:#3d5564;font-size:12px;min-height:21px;padding:1px 9px;}
QPushButton#tab:checked{background:#eff8f7;color:#00665f;border-bottom:2px solid #108b82;}
QWidget#plotbar QPushButton#action{font-size:12px;padding:1px 5px;}
QWidget#transport QPushButton{font-size:12px;}
QWidget#status{background:#edf1f4;}
QSlider::groove:horizontal{height:3px;background:#c9d5db;border-radius:1px;}
QSlider::sub-page:horizontal{background:#11877e;border-radius:1px;}
QSlider::handle:horizontal{background:white;border:2px solid #0b827d;width:9px;margin:-5px 0;border-radius:6px;}
QSlider::handle:horizontal:hover{background:#c4eeea;}
QSplitter::handle{background:#edf1f4;}
QSplitter::handle:hover{background:#7dbcb6;}
QScrollBar:vertical{background:transparent;width:6px;}
QScrollBar::handle:vertical{background:#c1cdd4;border-radius:3px;min-height:26px;}
QScrollBar::handle:vertical:hover{background:#8da7af;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:none;}
QPlainTextEdit{font:12px "Consolas","Microsoft YaHei UI";background:#f9fbfc;border:0;color:#243e50;padding:5px 9px;selection-background-color:#c5e6e2;}
QLabel#coords,QLabel#foot,QLabel#step,QLabel#position,QComboBox#probeReadout,QLabel#canvas,QPushButton#case{font-family:"Consolas","Microsoft YaHei UI";}
QLabel#step,QLabel#position{color:#415868;font-size:12px;padding:0 2px;}
QLabel#idTitle{font:13px "Consolas","Microsoft YaHei UI";color:#213a49;padding:0 3px;}
QMenu,QComboBox QAbstractItemView{font:13px "Segoe UI","Microsoft YaHei UI";}
QMenu{background:#fff;border:1px solid #dee6eb;padding:4px;}
QMenu::item{padding:6px 24px 6px 12px;border-radius:4px;}
QMenu::item:selected{background:#e4f2f0;color:#006661;}
QMenu::separator{height:1px;background:#e4eaee;margin:4px;}
"""
