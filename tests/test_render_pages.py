from PIL import Image

import reflow.render.pages as pages_module
from reflow.render.pages import page_filename, render_figures, render_pages


def test_render_pages_writes_one_webp_per_page(mixed_pdf, tmp_path):
    out = tmp_path / "pages"
    done = []
    render_pages(mixed_pdf, out, 4, width=200, workers=2, on_done=done.append)
    assert sorted(p.name for p in out.iterdir()) == [page_filename(n) for n in range(1, 5)]
    assert sum(done) == 4
    with Image.open(out / "0001.webp") as im:
        assert im.width == 200


def test_render_pages_pool_is_spawned_not_forked(mixed_pdf, tmp_path, monkeypatch):
    # pdfium is not fork-safe once the parent has initialized it, so the pool must spawn.
    started = []
    real_make_pool = pages_module.make_pool

    def spy(jobs):
        pool = real_make_pool(jobs)
        started.append(pool._mp_context.get_start_method())
        return pool

    monkeypatch.setattr(pages_module, "make_pool", spy)
    render_pages(mixed_pdf, tmp_path / "pages", 4, width=200, workers=2)
    assert started == ["spawn"]


def test_default_page_image_is_800_px_wide(mixed_pdf, tmp_path):
    render_pages(mixed_pdf, tmp_path, 1)
    with Image.open(tmp_path / "0001.webp") as im:
        assert im.width == 800


def test_render_figures_crops_to_bbox(mixed_pdf, tmp_path):
    sizes = render_figures(mixed_pdf, [(1, (72, 72, 172, 122), "fig.webp")], tmp_path)
    assert sizes == {"fig.webp": (200, 100)}  # 100 x 50 pt at 2 px/pt
    assert (tmp_path / "fig.webp").exists()
