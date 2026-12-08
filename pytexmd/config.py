__all__ = ["set_latex_replacements"]

LATEX_REPLACEMENTS = []

DEFAULT_MATHJAX_MACROS = {
    "ensuremath": ["{#1}", 1],
    "xspace": "",
    "ltortoise": r"\unicode[Noto Sans CJK SC, Yu Gothic, Microsoft YaHei, PingFang SC, sans-serif]{x3014}",
    "rtortoise": r"\unicode[Noto Sans CJK SC, Yu Gothic, Microsoft YaHei, PingFang SC, sans-serif]{x3015}",
    "ltsbrak": r"\mathopen{\ltortoise\mspace{1mu}}",
    "rtsbrak": r"\mathclose{\mspace{1mu}\rtortoise}",
    "LLcorner": r"\llcorner",
    "LLcornersymbol": r"\llcorner",
    "mathbbm": [r"\mathbb{#1}", 1],
    "mathds": [r"\mathbb{#1}", 1],
    "mathboondoxcal": [r"\mathscr{#1}", 1],
    "textsc": [r"\mathrm{#1}", 1],
    "textsf": [r"\mathsf{#1}", 1],
    "widebar": [r"\overline{#1}", 1],
    "widecheck": [r"\check{#1}", 1],
    "vcentcolon": r"\mathrel{:}",
    "bigtimes": r"\mathop{\unicode{x2A09}}",
    "displaylimits": r"\limits",
    "null": "",
    "De": r"\unicode{x0414}",
    "Sha": r"\unicode{x0428}",
    "ss": "ß",
    "i": "ı",
    "isoarrow": r"\xrightarrow{\sim}",
    "suchthat": r"\;\mid\;",
    "grpT": r"\mathbb{T}",
    "C": r"\mathbb{C}",
    "H": r"\mathbb{H}",
}


def set_latex_replacements(replacements):
    global LATEX_REPLACEMENTS
    LATEX_REPLACEMENTS = replacements

