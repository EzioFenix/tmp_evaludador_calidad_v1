"""Convierte los codigos de problema en una sola frase, sin lenguaje tecnico, con los dos que mas pesan."""
from . import puntaje

# codigo: (como se dice, nota de imagen de la que sale)
FRASES = {
    "UNREADABLE_TEXT": ("no se puede leer", None),
    "PARTIAL_TEXT": ("hay partes que no se leen", None),
    "BLURRY_TEXT": ("está borrosa", "nitidez"),
    "GLARE": ("tiene brillos que tapan el texto", "reflejos"),
    "UNDEREXPOSED": ("está muy oscura", "exposicion"),
    "OVEREXPOSED": ("está demasiado clara", "exposicion"),
    "LOW_CONTRAST": ("la letra casi no se distingue", "exposicion"),
    "INK_FAINT": ("la letra está muy clarita", "tinta"),
    "INK_HEAVY": ("tiene partes muy negras", "tinta"),
    "NOISY": ("tiene manchas o puntos", "tinta"),
    "CLIPPED_MARGIN": ("está cortada en la orilla", "encuadre"),
    "DARK_BORDER": ("tiene sombra en la orilla", "encuadre"),
    "HEAVY_SKEW": ("está chueca", "inclinacion"),
    "LOW_DPI": ("se escaneó en baja calidad", "resolucion"),
}
FIJOS = {"BLACK_PAGE": "La hoja salió toda negra.", "BLANK_PAGE": "La primera hoja está en blanco."}
SOBRE_LA_LECTURA = ("UNREADABLE_TEXT", "PARTIAL_TEXT")


def _costo(nota: str, hoja: dict) -> float:
    """Importancia de ese defecto: su peso por lo que le falta a la nota."""
    x = hoja["notas"].get(nota)
    return 0.0 if x is None else puntaje.PESOS.get(nota, 0) * (1.0 - x)


def resumen(hoja: dict, estado: str) -> str:
    codigos = hoja["problemas"]
    for codigo, frase in FIJOS.items():
        if codigo in codigos:
            return frase
    # Primero si se lee o no; despues las causas, de la que mas pesa a la que menos.
    orden = sorted((c for c in codigos if c in FRASES),
                   key=lambda c: (c not in SOBRE_LA_LECTURA,
                                  0 if c in SOBRE_LA_LECTURA else -_costo(FRASES[c][1], hoja)))
    frases = [FRASES[c][0] for c in orden[:2]]
    if hoja.get("encimado"):  # topa el puntaje (ver documento.py) y siempre se dice
        frases = ["se ve doble por el texto encimado"] + frases[:1]
    if hoja.get("giro"):  # ya se enderezo y no quita puntos; se avisa si queda lugar
        if not frases:
            return "Está volteada, pero se lee bien." if estado == "ok" else "Está volteada."
        frases = (frases + ["está volteada"])[:2]
    if not frases:
        return "Se ve bien." if estado == "ok" else "Cuesta un poco leerla."
    texto = " y ".join(frases)
    return texto[0].upper() + texto[1:] + "."
