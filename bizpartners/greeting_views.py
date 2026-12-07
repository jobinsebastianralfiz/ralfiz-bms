"""Season greetings: staff set them at /business-partners/greetings/; partners see them on their dashboard,
interns and employees on their staff-portal Home when ticked."""
import json

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from client_portal.chat_views import staff_required
from .models import BusinessPartner, SeasonGreeting

MAX_IMAGE = 4 * 1024 * 1024
MAX_ANIM = 3 * 1024 * 1024
DATE = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


class GreetingForm(forms.ModelForm):
    class Meta:
        model = SeasonGreeting
        fields = ['title', 'message', 'style', 'show_to_partners', 'countries', 'show_to_staff', 'starts_on', 'ends_on', 'effect', 'image', 'motion',
                  'animation', 'animation_place', 'is_active']
        widgets = {'message': forms.Textarea(attrs={'rows': 3}), 'starts_on': DATE, 'ends_on': DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('effect', 'motion', 'animation_place'):  # older forms may not send them: keep the default
            self.fields[name].required = False
        self._old_image = self.instance.image.name if self.instance.pk else ''
        self._old_anim = self.instance.animation.name if self.instance.pk else ''
        self.fields['animation'].widget.attrs['accept'] = '.json,application/json'
        self.fields['image'].widget.attrs['accept'] = 'image/png,image/webp,image/gif,image/jpeg'
        for f in self.fields.values():
            if not isinstance(f.widget, (forms.CheckboxInput, forms.ClearableFileInput)):
                f.widget.attrs.setdefault('class', 'form-control')

    def clean_image(self):
        img = self.cleaned_data.get('image')
        if img and hasattr(img, 'size') and getattr(img, 'content_type', None) is not None:
            if img.size > MAX_IMAGE:
                raise forms.ValidationError('That picture is over 4 MB. Save a smaller one (a PNG around 800 px tall is plenty).')
            if img.content_type not in ('image/png', 'image/webp', 'image/gif', 'image/jpeg'):
                raise forms.ValidationError('Use a PNG, WebP, GIF or JPG picture.')
        return img

    def _or_default(self, name):
        return self.cleaned_data.get(name) or SeasonGreeting._meta.get_field(name).default

    def clean_effect(self):
        return self._or_default('effect')

    def clean_motion(self):
        return self._or_default('motion')

    def clean_animation_place(self):
        return self._or_default('animation_place')

    def clean_animation(self):
        f = self.cleaned_data.get('animation')
        if f and getattr(f, 'content_type', None) is not None:  # a new upload
            if f.size > MAX_ANIM:
                raise forms.ValidationError('That animation is over 3 MB. Pick a lighter one.')
            if not f.name.lower().endswith('.json'):
                raise forms.ValidationError('Upload the Lottie JSON file (.json). On LottieFiles: Download, then Lottie JSON.')
            try:
                data = json.loads(f.read().decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                raise forms.ValidationError('That file is not a Lottie animation (it could not be read as JSON).')
            finally:
                f.seek(0)
            if not isinstance(data, dict) or 'layers' not in data or not {'w', 'h'} <= set(data):
                raise forms.ValidationError('That JSON file is not a Lottie animation.')
            if data.get('assets') and any(isinstance(a, dict) and str(a.get('p', '')).startswith('http') for a in data['assets']):
                raise forms.ValidationError('This animation loads pictures from another website. Use one with everything inside the file.')
        return f

    def save(self, commit=True):
        obj = super().save(commit)
        if commit:
            for old, new in ((self._old_image, obj.image.name), (self._old_anim, obj.animation.name)):
                if old and old != new:  # replaced or removed
                    obj.image.storage.delete(old)
        return obj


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
    from employees.models import Employee
    staff_count = Employee.objects.filter(status='active').count()
    for g in greetings:
        g.st = g.state(today)
        g.reach = len(g.partners())
        g.staff_reach = staff_count if g.show_to_staff else 0
    return render(request, 'bizpartners/greetings.html', {'greetings': greetings, 'today': today})


@staff_required
def greeting_form(request, pk=None):
    g = get_object_or_404(SeasonGreeting, pk=pk) if pk else None
    form = GreetingForm(request.POST or None, request.FILES or None, instance=g)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        who = [f'{len(saved.partners())} partner(s)'] if saved.show_to_partners else []
        if saved.show_to_staff:
            who.append('interns and employees')
        messages.success(request, f'"{saved.title}" saved. It shows to {" and ".join(who)} from '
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
