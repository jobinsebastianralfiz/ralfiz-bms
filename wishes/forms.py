from django import forms

from .models import Wish


class WishForm(forms.ModelForm):
    class Meta:
        model = Wish
        fields = ['title', 'message', 'message_friend', 'message_staff', 'message_intern', 'message_student', 'message_former', 'sign_off', 'show_video', 'whatsapp_text', 'ends_on', 'contact_line', 'website', 'instagram']
        widgets = {'message': forms.Textarea(attrs={'rows': 5}), 'message_friend': forms.Textarea(attrs={'rows': 5}),
                   'message_staff': forms.Textarea(attrs={'rows': 5}), 'message_intern': forms.Textarea(attrs={'rows': 5}),
                   'message_student': forms.Textarea(attrs={'rows': 5}), 'message_former': forms.Textarea(attrs={'rows': 5}), 'whatsapp_text': forms.Textarea(attrs={'rows': 2}),
                   'ends_on': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault('class', 'form-check-input' if isinstance(f, forms.BooleanField) else 'form-control')

        self.fields['message'].label = 'Message for clients'
        for f in ('message_friend', 'message_staff', 'message_intern', 'message_student', 'message_former'):
            self.fields[f].required = False

    def clean_whatsapp_text(self):
        text = self.cleaned_data['whatsapp_text']
        if '{link}' not in text:
            raise forms.ValidationError('Keep {link} in the text, or they get no link.')
        return text
