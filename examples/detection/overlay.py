"""Draw the detection example's boxes on the PNG. Install Pillow in the worker environment."""

from PIL import Image, ImageDraw

from app import detect, load, png_size
from oilab import HandlerError, Worker

worker = Worker(model_files=["app.py", "overlay.py", "model/detector.json"])
worker.setup(load)


@worker.handler()
def annotate(inputs: dict, ctx, model: dict) -> dict:
    path = inputs["image"].path
    width, height = png_size(path)
    if not (2 <= width <= 4096 and 2 <= height <= 4096):
        raise HandlerError("unsupported-input", "image dimensions outside the example limits")
    try:
        with Image.open(path, formats=["PNG"]) as source:
            image = source.convert("RGB")
    except (OSError, ValueError, SyntaxError) as error:
        raise HandlerError("input-unreadable", "invalid PNG") from error

    result = detect(inputs, ctx, model)
    # Keep the 16 × 16 guide sample readable without changing its ratio coordinates.
    if max(width, height) < 320:
        scale = 320 // max(width, height)
        width, height = width * scale, height * scale
        image = image.resize((width, height), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(image)
    colors = {"leaf": "#ffdb16", "fruit": "#ff5722", "spot": "#00dcff"}
    for box in result["objects"]:
        draw.rectangle(
            (
                round(box["x1"] * (width - 1)),
                round(box["y1"] * (height - 1)),
                round(box["x2"] * (width - 1)),
                round(box["y2"] * (height - 1)),
            ),
            outline=colors[box["label"]],
            width=max(1, min(width, height) // 160),
        )
    image.info.clear()
    image.save(result["overlay"], format="PNG")
    if result["overlay"].stat().st_size > 10 * 1024 * 1024:
        raise HandlerError("unsupported-input", "annotated PNG exceeds the output limit")
    return result


if __name__ == "__main__":
    worker.run()
