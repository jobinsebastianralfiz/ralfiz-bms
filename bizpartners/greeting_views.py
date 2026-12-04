"""Season greetings: staff set them at /business-partners/greetings/, partners see them on their dashboard."""
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from client_portal.chat_views import staff_required
from .models import BusinessPartner, SeasonGreeting

DATE = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


class GreetingForm(forms.ModelForm):
    class Meta:
        model = SeasonGreeting
        fields = ['title', 'message', 'style', 'countries', 'starts_on', 'ends_on', 'is_active']
        widgets = {'message': forms.Textarea(attrs={'rows': 3}), 'starts_on': DATE, 'ends_on': DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            if not isinstance(f.widget, forms.CheckboxInput):
                f.widget.attrs.setdefault('class', 'form-control')


def _partner_countries():
    seen = {}
    for c in BusinessPartner.objects.filter(is_active=True).values_list('country', flat=True):
        c = (c or '').strip()
        if c:
            seen[c.lower()] = c
    return sorted(seen.values())


@staff_required
def greeting_list(request):
    today = timezone.localdate()
    greetings = list(SeasonGreeting.objects.all())
    for g in greetings:
        g.st = g.state(today)
        g.reach = len(g.partners())
    return render(request, 'bizpartners/greetings.html', {'greetings': greetings, 'today': today})


@staff_required
def greeting_form(request, pk=None):
    g = get_object_or_404(SeasonGreeting, pk=pk) if pk else None
    form = GreetingForm(request.POST or None, instance=g)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        messages.success(request, f'"{saved.title}" saved. It shows to {len(saved.partners())} partner(s) from '
                                  f'{saved.starts_on:%d %b} to {saved.ends_on:%d %b %Y}.')
        return redirect('bizpartners:greetings')
    return render(request, 'bizpartners/greeting_form.html', {
        'form': form, 'editing': g, 'countries': _partner_countries(), 'year': timezone.localdate().year})


@staff_required
@require_POST
def greeting_delete(request, pk):
    g = get_object_or_404(SeasonGreeting, pk=pk)
    g.delete()
    messages.success(request, f'"{g.title}" deleted.')
    return redirect('bizpartners:greetings')
