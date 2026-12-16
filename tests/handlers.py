"""Module-level handlers for the worker tests (the handler process imports them by name)."""

import time

from oilab import HandlerError, InputFile, Table


def load():
    return {"factor": 2}


def echo(inputs, ctx, state):
    image = inputs["image"]
    samples = inputs["samples"]
    assert isinstance(image, InputFile) and isinstance(samples, Table)
    out = ctx.output_path("mask", ".png")
    out.write_bytes(image.path.read_bytes() + b"-mask")
    ctx.progress(0.5)
    return {
        "count": len(samples.rows) * state["factor"],
        "scanned": image.scanned,
        "mask": out,
        "media": image.media_type,
    }


def plain(inputs, ctx):
    return {"sum": inputs["a"] + inputs["b"]}


def read_local(inputs, ctx):
    table = inputs["table"]
    return {"rows": len(table.rows), "scanned": table.scanned}


def refuse(inputs, ctx):
    raise HandlerError("unsupported-input", f"cannot read {inputs['note']}")


def refuse_plainly(inputs, ctx):
    raise HandlerError("resource-exhausted", "out of GPU memory")


def crash(inputs, ctx):
    raise RuntimeError("weights missing")


def escape(inputs, ctx):
    from pathlib import Path

    outside = Path(ctx.output_dir).parent / "secret.txt"
    outside.write_text("x")
    return {"report": outside}


def not_a_number(inputs, ctx):
    return {"score": float("nan")}


def wait_for_cancel(inputs, ctx):
    for _ in range(200):
        if ctx.cancelled:
            ctx.raise_if_cancelled()
        time.sleep(0.05)
    return {"done": True}


def mark_started(ctx):
    # The work folder sits in the test's base folder: a mark there outlives the run and names it.
    (ctx.output_dir.parent.parent / f"started-{ctx.run_id}").write_text("x")


def hang(inputs, ctx):
    mark_started(ctx)
    time.sleep(120)
    return {"done": True}


def report_env(inputs, ctx):
    import os

    return {"key": "present" if any(k in os.environ for k in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY')) else "absent"}


def count_rows(inputs, ctx):
    return {"rows": len(inputs["samples"].rows)}


def custom_media(inputs, ctx):
    out = ctx.output_path("report", ".bin", media_type="application/x-oilab-test")
    out.write_bytes(b"payload")
    return {"report": out}


def empty_output(inputs, ctx):
    out = ctx.output_path("report", ".txt")
    out.write_bytes(b"")
    return {"report": out}


def text_file_output(inputs, ctx):
    out = ctx.output_path("report", ".txt")
    out.write_text("ok")
    return {"report": out}


def refuse_with_summary(inputs, ctx):
    raise HandlerError("resource-exhausted", f"GPU 0 full for {inputs['note']}", summary="GPU 메모리 부족")


def reply(inputs, ctx):
    return {"answer": inputs["prompt"].upper()}


def symlink_out(inputs, ctx):
    outside = ctx.output_dir.parent / "outside.txt"
    outside.write_text("x")
    link = ctx.output_path("report", ".txt")
    link.symlink_to(outside)
    return {"report": link}


def mark_ran(inputs, ctx):
    # The work folder sits in the test's base folder: leave a mark there that outlives the run.
    (ctx.output_dir.parent.parent / "handler-ran").write_text("x")
    return {"done": True}


def return_after_deadline(inputs, ctx):
    # Sees the stop notice and still hands back a result within the grace period.
    mark_started(ctx)
    while not ctx.cancelled:
        time.sleep(0.05)
    path = ctx.output_path("overlay", ".png")
    path.write_bytes(b"late")
    return {"done": True, "overlay": path}


def refuse_after_deadline(inputs, ctx):
    mark_started(ctx)
    while not ctx.cancelled:
        time.sleep(0.05)
    raise HandlerError("model-error", "gave up after the stop notice")


def marked_sum(inputs, ctx):
    mark_started(ctx)
    return {"sum": inputs["a"] + inputs["b"]}


def slow_setup():
    # Loading a model takes longer than the run has left.
    time.sleep(4)
    return None
