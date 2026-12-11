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
    scale = 2  # render at 2x so the image stays sharp when printed large
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8 * scale,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    qr_w, qr_h = qr_img.size
    padding_top = 58 * scale
    padding_bottom = 64 * scale
    canvas_w = max(qr_w, 360 * scale)
    canvas_h = padding_top + qr_h + padding_bottom
    canvas = Image.new("RGB", (canvas_w, canvas_h), "white")

    draw = ImageDraw.Draw(canvas)
    header_font = _load_font(13 * scale)
    header_text = (
        "Thanks from rocket distribution house manager\nShawon\n"
        "phone : 01772-200050"
    )
    draw.multiline_text(
        (canvas_w // 2, 7 * scale),
        header_text,
        fill="#0B4F71",
        font=header_font,
        anchor="ma",
        align="center",
        spacing=2 * scale,
    )

    qr_x = (canvas_w - qr_w) // 2
    canvas.paste(qr_img, (qr_x, padding_top))

    title_font = _load_font(18 * scale)
    sub_font = _load_font(13 * scale)

    title_text = shop_name[:40]
    bbox = draw.textbbox((0, 0), title_text, font=title_font)
    text_w = bbox[2] - bbox[0]
    draw.text(
        ((canvas_w - text_w) // 2, padding_top + qr_h + 6 * scale),
        title_text,
        fill="black",
        font=title_font,
    )

    if location:
        loc_text = location[:48]
        lbbox = draw.textbbox((0, 0), loc_text, font=sub_font)
        loc_w = lbbox[2] - lbbox[0]
        draw.text(
            ((canvas_w - loc_w) // 2, padding_top + qr_h + 32 * scale),
            loc_text,
            fill="#444444",
            font=sub_font,
        )

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()
