from django import forms

from .models import Wish


class WishForm(forms.ModelForm):
    class Meta:
        model = Wish
        fields = ['title', 'message', 'sign_off', 'whatsapp_text', 'ends_on', 'contact_line', 'website', 'instagram']
        widgets = {'message': forms.Textarea(attrs={'rows': 6}), 'whatsapp_text': forms.Textarea(attrs={'rows': 2}),
                   'ends_on': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault('class', 'form-control')

    def clean_whatsapp_text(self):
        text = self.cleaned_data['whatsapp_text']
        if '{link}' not in text:
            raise forms.ValidationError('Keep {link} in the text, or the client gets no link.')
        return text
