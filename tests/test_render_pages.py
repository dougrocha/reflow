from PIL import Image

from reflow.extract.crops import render_figures
from reflow.render.pages import page_filename, render_pages


def test_render_figures_crops_to_bbox(mixed_pdf, tmp_path):
    sizes = render_figures(mixed_pdf, [(1, (72, 72, 172, 122), "fig.webp")], tmp_path)
    assert sizes == {"fig.webp": (200, 100)}  # 100 x 50 pt at 2 px/pt
    assert (tmp_path / "fig.webp").exists()


def test_extra_widths_write_suffixed_files_and_keep_the_base_name(mixed_pdf, tmp_path):
    out = tmp_path / "pages"
    render_pages(mixed_pdf, out, 2, width=200, extra_widths=(400,), workers=1)
    assert sorted(p.name for p in out.iterdir()) == [
        "0001-400.webp", "0001.webp", "0002-400.webp", "0002.webp"]
    with Image.open(out / "0001.webp") as small, Image.open(out / "0001-400.webp") as big:
        assert (small.width, big.width) == (200, 400)
    assert page_filename(7) == "0007.webp" and page_filename(7, 1200) == "0007-1200.webp"
