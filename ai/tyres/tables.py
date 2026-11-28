"""Tablas de referencia del flanco: índice de carga (kg) y código de velocidad (km/h)."""

# Índice de carga ETRTO: capacidad máxima por neumático en kg.
LOAD_INDEX_KG = {
    50: 190, 51: 195, 52: 200, 53: 206, 54: 212, 55: 218, 56: 224, 57: 230, 58: 236, 59: 243,
    60: 250, 61: 257, 62: 265, 63: 272, 64: 280, 65: 290, 66: 300, 67: 307, 68: 315, 69: 325,
    70: 335, 71: 345, 72: 355, 73: 365, 74: 375, 75: 387, 76: 400, 77: 412, 78: 425, 79: 437,
    80: 450, 81: 462, 82: 475, 83: 487, 84: 500, 85: 515, 86: 530, 87: 545, 88: 560, 89: 580,
    90: 600, 91: 615, 92: 630, 93: 650, 94: 670, 95: 690, 96: 710, 97: 730, 98: 750, 99: 775,
    100: 800, 101: 825, 102: 850, 103: 875, 104: 900, 105: 925, 106: 950, 107: 975, 108: 1000,
    109: 1030, 110: 1060, 111: 1090, 112: 1120, 113: 1150, 114: 1180, 115: 1215, 116: 1250,
    117: 1285, 118: 1320, 119: 1360, 120: 1400, 121: 1450, 122: 1500, 123: 1550, 124: 1600,
    125: 1650, 126: 1700, 127: 1750, 128: 1800, 129: 1850, 130: 1900,
}

# Código de velocidad: velocidad máxima en km/h. "(Y)" significa más de 300 km/h.
SPEED_KMH = {
    "B": 50, "C": 60, "D": 65, "E": 70, "F": 80, "G": 90, "J": 100, "K": 110, "L": 120,
    "M": 130, "N": 140, "P": 150, "Q": 160, "R": 170, "S": 180, "T": 190, "U": 200,
    "H": 210, "V": 240, "W": 270, "Y": 300,
}

# Construcción: letra(s) delante del diámetro de llanta.
# ZR/VR/HR son radiales con la velocidad incluida en la construcción (marcaje antiguo o >240 km/h).
CONSTRUCTIONS = {
    "R": "R", "ZR": "R", "VR": "R", "HR": "R", "WR": "R", "YR": "R", "RF": "R",
    "D": "D", "B": "B",
}
# Velocidad mínima implícita cuando la construcción la incluye y no hay código de servicio.
CONSTRUCTION_SPEED = {"ZR": "V", "VR": "V", "HR": "H", "WR": "W", "YR": "Y"}

VALID_WIDTHS = range(105, 400, 5)          # 105–395 mm, de 5 en 5
VALID_ASPECTS = set(range(25, 100, 5)) | {82}   # 82 existe en series antiguas
VALID_RIMS = {float(r) for r in range(10, 25)} | {16.5, 17.5, 19.5, 22.5}

# Marcas habituales del flanco que conviene conservar como flags.
FLAG_PATTERNS = {
    "XL": r"\b(?:XL|EXTRA\s*LOAD)\b",
    "REINFORCED": r"\b(?:RF|REINF(?:ORCED)?)\b(?!\s*\d)",
    "RUN_FLAT": r"\b(?:RUN\s*FLAT|RFT|ROF|SSR|ZP|DSST|EMT)\b",
    "M+S": r"\bM\s*[+&/]\s*S\b|\bMS\b",
    "3PMSF": r"\b3PMSF\b",
    "C": r"(?<=\d)C\b",
}
