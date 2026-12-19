from django import template

register = template.Library()


@register.inclusion_tag('wishes/_quick_send.html', takes_context=True)
def quick_wish(context):
    """The dashboard box: type a name, get a private card to send."""
    from ..views import current_wish
    wish = current_wish()
    return {'wish': wish, 'sent': wish.links.exclude(kind='general').count() if wish else 0,
            'opened': wish.links.filter(opens__gt=0).count() if wish else 0,
            'csrf_token': context.get('csrf_token')}
