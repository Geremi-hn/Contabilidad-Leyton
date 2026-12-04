"""Genera assets/icono.ico y assets/icono.png (cuadrado redondeado #1b4965 con 'PC')."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "assets"
FONDO = "#1b4965"
TAMANOS = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _fuente(tam: int) -> ImageFont.ImageFont:
    for nombre in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nombre, tam)
        except OSError:
            continue
    return ImageFont.load_default()


def dibujar(base: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (base, base), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, base - 1, base - 1), radius=int(base * 0.22), fill=FONDO)
    fuente = _fuente(int(base * 0.52))
    d.text((base / 2, base / 2), "PC", font=fuente, fill="white", anchor="mm")
    # Línea de "libro mayor" bajo el texto
    y = int(base * 0.80)
    d.rounded_rectangle((int(base * 0.28), y, int(base * 0.72), y + int(base * 0.03)), radius=8, fill="white")
    return img


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    grande = dibujar()
    png = grande.resize((256, 256), Image.LANCZOS)
    png.save(SALIDA / "icono.png")
    png.save(SALIDA / "icono.ico", format="ICO", sizes=TAMANOS)
    print(f"Iconos generados en {SALIDA}")


if __name__ == "__main__":
    main()
