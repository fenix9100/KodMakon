import markdown
import nh3
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

ALLOWED_TAGS = {
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'p', 'pre', 'code', 'ul', 'ol', 'li',
    'strong', 'em', 'b', 'i', 'u', 's',
    'a', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
    'img', 'blockquote', 'br', 'hr', 'span', 'div'
}

ALLOWED_ATTRIBUTES = {
    'a': {'href', 'title', 'target'},
    'img': {'src', 'alt', 'title', 'width', 'height'},
    'code': {'class'},
    'pre': {'class'},
    'span': {'class'},
    'div': {'class'},
    'table': {'class'},
    'th': {'colspan', 'rowspan'},
    'td': {'colspan', 'rowspan'},
}


@register.filter(name='render_markdown')
def render_markdown(value):
    """
    Markdown yoki HTML matnini xavfsiz HTML'ga aylantiradi.
    1. markdown kutubxonasi (fenced_code, tables, nl2br) orqali formatlaydi.
    2. nh3 yordamida XSS (script, onerror, javascript: va h.k.) dan tozalaydi.
    """
    if not value:
        return ""
    raw_html = markdown.markdown(
        str(value),
        extensions=['fenced_code', 'tables', 'nl2br']
    )
    clean_html = nh3.clean(
        raw_html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={'http', 'https', 'mailto'},
    )
    return mark_safe(clean_html)
