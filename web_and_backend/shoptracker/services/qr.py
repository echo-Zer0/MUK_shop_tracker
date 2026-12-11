"""QR code image generation with header and shop name caption."""

from __future__ import annotations

import io

import qrcode
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int = 18) -> ImageFont.ImageFont:
    """Load a readable font across Linux/Windows with Pillow fallback."""
    for font_name in ("DejaVuSans-Bold.ttf", "arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def render_shop_qr_png(qr_token: str, shop_name: str, location: str = "") -> bytes:
    """Render a PNG QR code for SHOPTRACK:<qr_token> with header and shop name caption."""
    payload = f"SHOPTRACK:{qr_token}"
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    qr_w, qr_h = qr_img.size
    padding_top = 58
    padding_bottom = 64
    canvas_w = max(qr_w, 360)
    canvas_h = padding_top + qr_h + padding_bottom
    canvas = Image.new("RGB", (canvas_w, canvas_h), "white")

    draw = ImageDraw.Draw(canvas)
    header_font = _load_font(14)
    header_text = (
        "Thanks from rocket distribution house manager, Shawon\n"
        "phone : 01772-200050"
    )
    draw.multiline_text(
        (canvas_w // 2, 7),
        header_text,
        fill="#0B4F71",
        font=header_font,
        anchor="ma",
        align="center",
        spacing=2,
    )

    qr_x = (canvas_w - qr_w) // 2
    canvas.paste(qr_img, (qr_x, padding_top))

    title_font = _load_font(18)
    sub_font = _load_font(13)

    title_text = shop_name[:40]
    bbox = draw.textbbox((0, 0), title_text, font=title_font)
    text_w = bbox[2] - bbox[0]
    draw.text(
        ((canvas_w - text_w) // 2, padding_top + qr_h + 6),
        title_text,
        fill="black",
        font=title_font,
    )

    if location:
        loc_text = location[:48]
        lbbox = draw.textbbox((0, 0), loc_text, font=sub_font)
        loc_w = lbbox[2] - lbbox[0]
        draw.text(
            ((canvas_w - loc_w) // 2, padding_top + qr_h + 32),
            loc_text,
            fill="#444444",
            font=sub_font,
        )

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()
