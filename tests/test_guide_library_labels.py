"""Bilingual guide tools with synthetic content and no database or services."""
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from jinja2 import Environment, FileSystemLoader


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
POST = dict(id=3, name="fixture Tên", place="fixture Huế",
            title="fixture <bài viết>", content="fixture nội dung", created_at="fixture 2026")
DRAFT = dict(title="fixture Huế", body="fixture Kịch bản", created_at="2026-01-01T00:00:00Z",
             draft_id="draft", version_id="one")


class LabelCheck(HTMLParser):
    """Replacing textContent on any parent control would discard its children."""

    def __init__(self):
        super().__init__()
        self.active = False
        self.labels = set()

    def handle_starttag(self, tag, attrs):
        assert not self.active, f"Translation would remove {tag}"
        labels = dict(attrs)
        if "data-ui-en" in labels:
            self.active = True
            assert "fixture" not in labels["data-ui-en"]
            self.labels.add(labels["data-ui-en"])

    def handle_data(self, data):
        if self.active:
            assert "fixture" not in data

    def handle_endtag(self, tag):
        self.active = False


def render(template, **kwargs):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    page = env.get_template(template + ".html").render(
        request=SimpleNamespace(path="/kho-nghe", args={}, endpoint="knowledge", url_root="/"),
        csrf_token="fixture-csrf", csrf="fixture-csrf", get_flashed_messages=lambda: [],
        url_for=lambda name, **params: "/" + name + "?" + urlencode(params), **kwargs)
    check = LabelCheck()
    check.feed(page)
    return page, check.labels


def test_verification_preserves_upload_and_review():
    page, labels = render("guide_apply")
    assert "Submit application" in labels and any("2 MB" in text for text in labels)
    assert 'method="post" enctype="multipart/form-data"' in page and "fixture-csrf" in page
    assert 'name="card_image" accept=".jpg,.jpeg,.png,.webp"' in page
    assert 'aria-describedby="guide-card-image-help" required' in page
    assert 'data-placeholder-en="Domestic / International"' in page
    assert 'name="card_number" required' in page and 'name="card_type" required' in page


@pytest.mark.parametrize("allowed", [False, True])
def test_library_permissions_and_post_data(allowed):
    page, labels = render("knowledge", rows=[POST], q='fixture "Huế"', can_contribute=allowed)
    assert 'data-aria-en="Guide library"' in page and 'data-placeholder-en="Destination or skill"' in page
    assert "/kho-nghe/thuyet-minh" in page and "fixture &#34;Huế&#34;" in page
    assert ('href="/kho-nghe/viet-bai"' in page) is allowed
    assert ("Share your experience" in labels) is allowed
    for key in ("name", "content", "place", "created_at"):
        assert POST[key] in page
    assert "fixture &lt;bài viết&gt;" in page


def test_library_search_distinguishes_empty_library_and_no_results():
    assert "No matching posts" in render("knowledge", rows=[], q="fixture")[1]
    assert "No posts in the guide library yet." in render("knowledge", rows=[], q="")[1]


def test_post_detail_preserves_customer_title_and_body():
    page, labels = render("knowledge_detail", post=POST)
    assert "Shared by" in labels and "Guide tips" not in labels
    assert page.count("fixture &lt;bài viết&gt;") == 2 and POST["content"] in page
    assert "Guide tips" in render("knowledge_detail", post={**POST, "place": ""})[1]


def test_post_form_has_labels_and_review_step():
    page, labels = render("knowledge_write")
    assert "Submit for review" in labels and "fixture-csrf" in page
    for key in ("title", "place", "content"):
        assert f'for="post-{key}"' in page and f'id="post-{key}" name="{key}"' in page
    assert page.count('data-placeholder-en=') == 3


@pytest.mark.parametrize("logged_in,verified,invited", [(False,False,False), (True,False,True), (True,True,False)])
def test_championship_invitation_keeps_existing_eligibility(logged_in, verified, invited):
    page, labels = render("championship", mode="landing", authenticated=logged_in, eligible=verified,
                          leaders=[dict(name="fixture leader", score=21)])
    assert ("Verify your guide profile" in labels) is invited
    assert ('href="/tai-khoan/xac-minh-huong-dan-vien"' in page.split('<main', 1)[1].split('</main>', 1)[0]) is invited
    assert "fixture leader" in page and "21/200" in page


def test_saved_scripts_preserve_version_and_edit_content():
    page, labels = render("saved_narrations", draft_id="draft", rows=[DRAFT], edit_id="two",
                          edit_error="Nội dung bản nháp không hợp lệ.", edit_body="fixture đang sửa")
    assert "The draft content is invalid." in labels and "Save a new version" in labels
    assert 'name="version_id" value="two"' in page and "fixture-csrf" in page
    assert 'data-offline-id="narration-draft-one"' in page
    assert 'data-offline-body>fixture Kịch bản<' in page and "fixture đang sửa</textarea>" in page
    assert "No saved scripts yet." in render("saved_narrations", draft_id=None, rows=[])[1]
