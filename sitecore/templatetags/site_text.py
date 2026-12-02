from django import template

from sitecore.locale_text import translate

register = template.Library()


@register.filter
def t(value, language):
    return translate(value, language)
