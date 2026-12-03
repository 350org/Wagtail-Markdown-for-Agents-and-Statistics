"""HTML → Markdown conversion.

Every HTML path — rich text, plain text and the template fallback — goes
through :func:`convert_html`, so all produce the same headings, lists, code
fences and spacing, and the conversion hooks apply to each. markdownify drops
``<script>`` and ``<style>`` elements together with their contents, and
``<template>`` is dropped the same way; the tests pin that behaviour. An
``<iframe>`` with a web address becomes a link to it (#82). An image with no
source to fetch (``src="#"``) and an ``<a>`` without ``href`` that only runs a
script are dropped (#83). Text is escaped so it renders back as the page shows
it: markdownify's ``*`` and ``_``, plus backticks and a ``<`` that would open
raw HTML; bold or italic around punctuation only loses its markers (#101).

Hooks (Wagtail's ``hooks.register``; run by ``order``, then registration order):

``markdown_pre_convert(html, block, context)``
    Return the HTML to convert, or ``None`` to leave it unchanged. Hooks chain:
    each receives the previous one's result.
``construct_markdown_converter_options(options, block, context)``
    Mutate the markdownify options dict in place; the return value is ignored.

Exceptions raised by a hook propagate.
"""

import re

from django.conf import settings
from django.utils.html import escape
from markdownify import ATX, MarkdownConverter
from wagtail import hooks
from wagtail.rich_text import expand_db_html
from wagtail.rich_text.rewriters import FIND_EMBED_TAG, extract_attrs

PRE_CONVERT_HOOK = "markdown_pre_convert"
CONVERTER_OPTIONS_HOOK = "construct_markdown_converter_options"

_CODE_LANGUAGE_PREFIXES = ("language-", "lang-")

# ASCII whitespace only, so a non-breaking space in link text survives.
_WHITESPACE_RUN = re.compile(r"[ \t\n\r\f\v]+")


def convert_html(html: str, block, context) -> str:
    """Convert HTML produced for ``block`` to Markdown, applying the conversion hooks."""
    for hook in hooks.get_hooks(PRE_CONVERT_HOOK):
        result = hook(html, block, context)
        if result is not None:
            html = result

    options = {
        "heading_style": ATX,
        "bullets": "-",
        "code_language_callback": _code_language,
    }
    for hook in hooks.get_hooks(CONVERTER_OPTIONS_HOOK):
        hook(options, block, context)

    return _Converter(**options).convert(str(html)).strip()


def expand_rich_text(source: str) -> str:
    """Expand Wagtail's stored rich-text references to plain HTML.

    Page links, document links and image embeds expand as Wagtail renders them.
    Media embeds become links to their URL first: expanding them would call
    the provider's oEmbed API during generation, and an agent needs the URL,
    not a player.
    """
    return expand_db_html(FIND_EMBED_TAG.sub(_media_embed_to_link, source))


def _media_embed_to_link(match) -> str:
    attrs = extract_attrs(match.group(1))
    if attrs.get("embedtype") != "media" or not attrs.get("url"):
        return match.group(0)
    url = escape(attrs["url"])
    return f'<a href="{url}">{url}</a>'


def absolute_url(url: str) -> str:
    """Prefix a site-relative URL with ``WAGTAILADMIN_BASE_URL`` when it is set.

    Wagtail's ``Rendition.full_url`` rule, applied to every image URL in the
    output — block images and rich-text images alike — so an agent reading the
    export elsewhere can fetch them. Other URLs are left as they are.
    """
    base = getattr(settings, "WAGTAILADMIN_BASE_URL", "")
    if base and url.startswith("/") and not url.startswith("//"):
        return base.rstrip("/") + url
    return url


def _code_language(pre) -> str | None:
    """Read a language hint from ``class="language-x"`` on ``<pre>`` or its ``<code>``."""
    classes = list(pre.get("class") or [])
    code = pre.find("code")
    if code is not None:
        classes += code.get("class") or []
    for name in classes:
        for prefix in _CODE_LANGUAGE_PREFIXES:
            if name.startswith(prefix):
                return name[len(prefix) :]
    return None


class _Converter(MarkdownConverter):
    def escape(self, text, parent_tags):
        # markdownify escapes * and _ in text. Two more characters change how
        # a CommonMark renderer reads prose (#101): a backtick opens a code
        # span, and a "<" written as text before a letter, "/", "!" or "?"
        # passes through as raw HTML, so "<tag>" vanishes and "<code>" turns
        # what follows into code. Code and <pre> text never reach here.
        # markdownify's escape_misc would cover both, but also escapes "=",
        # "&", "1." and "[" on every page for these rare cases.
        text = super().escape(text, parent_tags)
        return _RAW_HTML_START.sub(r"\\<", text.replace("`", r"\`"))

    def convert_b(self, el, text, parent_tags):
        if _has_no_words(text, parent_tags):
            return text
        return super().convert_b(el, text, parent_tags)

    def convert_em(self, el, text, parent_tags):
        if _has_no_words(text, parent_tags):
            return text
        return super().convert_em(el, text, parent_tags)

    convert_strong = convert_b
    convert_i = convert_em

    def convert_a(self, el, text, parent_tags):
        # Markdown link text may only hold inline content. A link that wraps a
        # whole card (image, heading, tags, summary) would otherwise put blank
        # lines inside the brackets, and parsers end the link at the first
        # one. Keep the text on one line; the block elements below drop their
        # markers inside a link, so nothing but the line breaks is lost.
        #
        # Runs of whitespace become one space but are not trimmed: the parent's
        # chomp() moves a space at either end outside the brackets, so
        # `material<a> carbon footprint </a>threshold` keeps its word breaks.
        # Non-breaking spaces are not whitespace here and are kept.
        if el.get("href") and "_noformat" not in parent_tags:
            text = _WHITESPACE_RUN.sub(" ", text)
        elif _is_scripted_control(el):
            # No href and an event handler: a slideshow arrow or a toggle, a
            # control for a script rather than content (#83). A named anchor
            # without one still converts to its content.
            return ""
        return super().convert_a(el, text, parent_tags)

    def convert_hN(self, n, el, text, parent_tags):
        if _inside_link(el):
            return f" {text.strip()} "
        return super().convert_hN(n, el, text, parent_tags)

    def convert_li(self, el, text, parent_tags):
        if _inside_link(el):
            return f" {text.strip()} "
        return super().convert_li(el, text, parent_tags)

    def convert_blockquote(self, el, text, parent_tags):
        if _inside_link(el):
            return f" {(text or '').strip()} "
        return super().convert_blockquote(el, text, parent_tags)

    def convert_template(self, el, text, parent_tags):
        # A browser never renders <template> content: it is inert markup for
        # scripts to clone. Other hidden markup is kept, because the HTML alone
        # can't tell a collapsed panel or a <noscript> link from noise.
        return ""

    def convert_iframe(self, el, text, parent_tags):
        # An iframe has no text, so it would convert to nothing and the agent
        # would lose the only pointer to the embed (a map, a quiz, a form).
        # Link to its source instead, as EmbedBlock and rich-text media embeds
        # do (#82). Inside a link it gives its text only: link text must stay
        # inline, and a link can't hold another one.
        url = _iframe_url(el.get("src"))
        if not url or _inside_link(el):
            return text
        title = " ".join((el.get("title") or "").split())
        label = self.escape(title or url, parent_tags).replace("[", r"\[").replace("]", r"\]")
        destination = url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
        before = " " if _touches_text(el.previous_sibling, at_end=True) else ""
        after = " " if _touches_text(el.next_sibling, at_end=False) else ""
        return f"{before}[{label}]({destination}){after}"

    def convert_img(self, el, text, parent_tags):
        # alt="" marks an image as decorative (WCAG), the HTML equivalent of a
        # decorative ImageBlock. A missing alt says nothing, so it is kept.
        if el.get("alt") == "":
            return ""
        # A missing, empty or fragment-only src (src="#") is a placeholder for
        # a script to fill: there is no image to fetch (#83).
        src = (el.get("src") or "").strip()
        if not src or src.startswith("#"):
            return ""
        el["src"] = absolute_url(src)
        markdown = super().convert_img(el, text, parent_tags)
        if not markdown:
            return markdown
        before = " " if _touches_text(el.previous_sibling, at_end=True) else ""
        after = " " if _touches_text(el.next_sibling, at_end=False) else ""
        return f"{before}{markdown}{after}"


# A "<" that CommonMark would read as the start of a tag, closing tag, comment,
# declaration or processing instruction.
_RAW_HTML_START = re.compile(r"<(?=[A-Za-z/!?])")


def _has_no_words(text, parent_tags) -> bool:
    """Whether bold or italic text holds no letter or digit: punctuation, symbols, spaces.

    Its markers would carry no meaning, and after a letter they can't open:
    ``wrong**.**`` renders with literal asterisks (#101). The text is kept
    without them, spaces included, so ``one<b> </b>two`` keeps its word break.
    """
    return "_noformat" not in parent_tags and not any(char.isalnum() for char in text)


def _is_scripted_control(el) -> bool:
    """Whether a link-less ``<a>`` carries an event handler (``onclick`` and the like)."""
    return not el.get("href") and any(name.lower().startswith("on") for name in el.attrs)


def _iframe_url(src) -> str:
    """An iframe's source as a URL an agent can open, or ``""``.

    Only web pages: ``about:blank``, ``javascript:``, ``data:`` and fragment
    sources have nothing to fetch. A protocol-relative source is given
    ``https:``, because a Markdown link has no page to inherit a scheme from.
    """
    src = (src or "").strip()
    if src.startswith("//"):
        return "https:" + src
    if src.startswith("/"):
        return absolute_url(src)
    if src.lower().startswith(("http://", "https://")):
        return src
    return ""


def _inside_link(el) -> bool:
    """Whether ``el`` sits inside a link, whose text must stay inline.

    An ``<a>`` without ``href`` (a named anchor) is not a link: it converts to
    its plain content, so headings and lists inside it keep their markers.
    """
    link = el.find_parent("a")
    return link is not None and bool(link.get("href"))


# Elements that start or end their own line in Markdown, so an image beside one
# doesn't run into text.
_LINE_ELEMENTS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "details", "div", "dl",
        "dt", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5",
        "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table",
        "ul",
    }
)  # fmt: skip


# Elements conversion drops with their contents, so nothing can touch them.
_DROPPED_ELEMENTS = frozenset({"script", "style", "template"})


def _touches_text(sibling, *, at_end: bool) -> bool:
    """Whether an image's neighbour would run into it without a space."""
    if sibling is None:
        return False
    if isinstance(sibling, str):
        text = str(sibling)
        if not text:
            return False
        return not (text[-1] if at_end else text[0]).isspace()
    return sibling.name not in _LINE_ELEMENTS | _DROPPED_ELEMENTS
