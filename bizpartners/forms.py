from decimal import ROUND_HALF_UP, Decimal

from django import forms
from django.db.models import Q
from django.utils import timezone

from .models import (BusinessPartner, JointCredential, JointExpense, JointInvoice, JointInvoiceItem, JointPayment,
                     JointProject, JointQuote, JointUpdate)


class _Styled(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                continue
            w.attrs.setdefault('class', 'form-control')
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault('rows', 3)


DATE = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


class BusinessPartnerForm(_Styled):
    class Meta:
        model = BusinessPartner
        fields = ['company_name', 'name', 'email', 'phone', 'whatsapp', 'country', 'city', 'address',
                  'tax_number', 'currency', 'default_partner_share', 'notes', 'is_active']
        labels = {'name': 'Contact person', 'company_name': 'Company name'}


class JointProjectForm(_Styled):
    class Meta:
        model = JointProject
        fields = ['title', 'client_name', 'status', 'cancelled_on', 'cancel_amount', 'cancel_reason', 'cancel_note', 'ask_offer',
                  'progress', 'deal_type', 'contract_value', 'partner_share_percent', 'amc_amount', 'amc_cycle', 'amc_start_date', 'server_amount',
                  'server_cycle', 'server_start_date', 'recurring_end_date',
                  'start_date', 'deadline', 'completed_date', 'linked_project', 'repo_url', 'live_url',
                  'description', 'notes', 'internal_notes']
        widgets = {'start_date': DATE, 'deadline': DATE, 'completed_date': DATE, 'amc_start_date': DATE,
                   'cancelled_on': DATE, 'cancel_reason': forms.Textarea(attrs={'rows': 3}),
                   'cancel_note': forms.Textarea(attrs={'rows': 6}),
                   'server_start_date': DATE, 'recurring_end_date': DATE}
        labels = {'notes': 'Notes for the partner'}

    deal_toggle = True
    SPLIT_ONLY = ('partner_share_percent',)
    FIXED_ONLY = ('amc_amount', 'amc_cycle', 'amc_start_date', 'server_amount', 'server_cycle',
                  'server_start_date', 'recurring_end_date')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.SPLIT_ONLY:
            self.fields[name].widget.attrs['data-deal'] = 'split'
        for name in self.FIXED_ONLY:
            self.fields[name].widget.attrs['data-deal'] = 'fixed'
            self.fields[name].required = False
        for name in self.CANCEL_ONLY:
            self.fields[name].widget.attrs['data-cancel'] = '1'
        # Show the standard note so staff see what the partner reads, and can change it.
        if not (self.instance and self.instance.cancel_note):
            self.initial['cancel_note'] = JointProject.DEFAULT_CANCEL_NOTE

    CANCEL_ONLY = ('cancelled_on', 'cancel_amount', 'cancel_reason', 'cancel_note', 'ask_offer')

    def clean_cancel_note(self):
        note = (self.cleaned_data.get('cancel_note') or '').strip()
        # Unchanged standard text is stored blank, so a later wording change reaches old projects too.
        same = ' '.join(note.split()) == ' '.join(JointProject.DEFAULT_CANCEL_NOTE.split())
        return '' if same else note

    def clean(self):
        data = super().clean()
        if data.get('status') != 'cancelled':
            data['cancel_amount'], data['cancelled_on'], data['ask_offer'] = None, None, False
        elif data.get('cancel_amount') is not None:
            if data.get('contract_value') is not None and data['cancel_amount'] > data['contract_value']:
                self.add_error('cancel_amount', 'Should not be more than the original amount.')
            if not data.get('cancelled_on'):
                data['cancelled_on'] = timezone.localdate()
        for key in ('amc', 'server'):
            if data.get(f'{key}_amount') is None:
                data[f'{key}_amount'] = Decimal('0')
            if not data.get(f'{key}_cycle'):
                data[f'{key}_cycle'] = 'yearly'
        if data.get('deal_type') == 'fixed':
            for key, label in (('amc', 'AMC'), ('server', 'server charges')):
                if (data.get(f'{key}_amount') or 0) > 0 and not data.get(f'{key}_start_date'):
                    self.add_error(f'{key}_start_date', f'Pick the date the {label} start.')
        return data
        self.fields['linked_project'].queryset = self.fields['linked_project'].queryset.select_related('client')
        self.fields['linked_project'].required = False


class ProjectRequestForm(forms.Form):
    """The partner's "Start a new project": becomes a Lead, so nothing is owed until staff confirm it."""
    title = forms.CharField(max_length=255, label='Project name')
    client_name = forms.CharField(max_length=255, required=False, label='Who is it for?',
                                  help_text='Your client, or leave blank if it is for you.')
    description = forms.CharField(max_length=5000, label='What do you need?',
                                  widget=forms.Textarea(attrs={'rows': 6}))
    budget = forms.CharField(max_length=80, required=False, label='Budget (optional)')
    wanted_by = forms.DateField(required=False, label='Needed by (optional)', widget=DATE)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def full_description(self):
        d = self.cleaned_data
        extra = [d['budget'] and f"Budget: {d['budget']}",
                 d['wanted_by'] and f"Needed by: {d['wanted_by']:%d %b %Y}"]
        return '\n'.join([d['description'], *[('\n' if n == 0 else '') + x for n, x in enumerate(filter(None, extra))]])


class JointCredentialForm(_Styled):
    class Meta:
        model = JointCredential
        fields = ['kind', 'name', 'url', 'username', 'password', 'notes', 'shared_with_partner']
        # Plain text so an edit shows the saved password instead of blanking it.
        widgets = {'password': forms.TextInput(attrs={'autocomplete': 'off', 'spellcheck': 'false'}),
                   'username': forms.TextInput(attrs={'autocomplete': 'off'})}


class JointQuoteForm(_Styled):
    class Meta:
        model = JointQuote
        fields = ['title', 'amount', 'quote_date', 'valid_until', 'status', 'details', 'file']
        widgets = {'quote_date': DATE, 'valid_until': DATE}


class JointInvoiceForm(_Styled):
    class Meta:
        model = JointInvoice
        fields = ['title', 'status', 'issue_date', 'due_date', 'discount', 'pay_details', 'notes']
        widgets = {'issue_date': DATE, 'due_date': DATE,
                   'pay_details': forms.Textarea(attrs={'rows': 3}), 'notes': forms.Textarea(attrs={'rows': 3})}


class JointInvoiceItemForm(_Styled):
    class Meta:
        model = JointInvoiceItem
        fields = ['project', 'description', 'quantity', 'unit_price']

    def __init__(self, *args, partner=None, **kwargs):
        super().__init__(*args, **kwargs)
        if partner is None:  # a one-project invoice: every line is that project's
            del self.fields['project']
        else:
            f = self.fields['project']
            f.queryset = partner.projects.order_by('title')
            f.required = True
            f.empty_label = 'Project…'


class _InvoiceItems(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        lines = [f.cleaned_data for f in self.forms if f.cleaned_data and not f.cleaned_data.get('DELETE')]
        self.subtotal = sum((l['quantity'] * l['unit_price'] for l in lines), Decimal('0'))
        if self.subtotal <= 0:
            raise forms.ValidationError('Add at least one line with an amount.')


JointInvoiceItems = forms.inlineformset_factory(
    JointInvoice, JointInvoiceItem, form=JointInvoiceItemForm, formset=_InvoiceItems, extra=0, min_num=1)


class _ConvertedForm(_Styled):
    """Payment/expense form: type what was paid in the currency it was paid in.

    When that currency differs from the project's, the exchange rate turns it
    into the project currency (`amount`), which the split and totals use.
    """
    converter = True

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        cur = project.currency
        self.project_currency = cur
        f = self.fields
        f['paid_currency'].required = True
        f['paid_currency'].choices = [c for c in f['paid_currency'].choices if c[0]]
        f['paid_currency'].label = 'Paid in'
        f['paid_amount'].required = True
        f['paid_amount'].label = 'Amount paid'
        f['exchange_rate'].label = f'Rate (paid currency per 1 {cur})'
        f['exchange_rate'].help_text = f'e.g. 23.45 if 1 {cur} = 23.45 INR. Ignored when paid in {cur}.'
        f['exchange_rate'].widget.attrs.update({'step': '0.0001', 'min': '0'})
        # model_to_dict has already put blanks in self.initial, so assign, don't setdefault.
        inst = self.instance
        if not inst._state.adding:  # UUID pk is set before save, so pk can't tell
            if not inst.paid_currency:
                self.initial['paid_currency'] = cur
                self.initial['paid_amount'] = inst.amount
        elif not self.is_bound:
            last = self._last_used()
            self.initial['paid_currency'] = last.paid_currency if last else cur
            if last and last.paid_currency != cur and last.exchange_rate:
                self.initial['exchange_rate'] = last.exchange_rate

    def _last_used(self):
        """The latest payment or expense on any of this partner's projects."""
        from .models import JointExpense, JointPayment
        found = []
        for model in (JointPayment, JointExpense):
            obj = (model.objects.filter(project__partner_id=self.project.partner_id)
                   .exclude(paid_currency='').order_by('-created_at').first())
            if obj:
                found.append(obj)
        return max(found, key=lambda o: o.created_at) if found else None

    def clean(self):
        data = super().clean()
        cur, paid = data.get('paid_currency'), data.get('paid_amount')
        if not cur or paid is None:
            return data
        if paid <= 0:
            self.add_error('paid_amount', 'Enter an amount above zero.')
            return data
        if cur == self.project_currency:
            data['exchange_rate'] = Decimal('1')
            amount = paid
        else:
            rate = data.get('exchange_rate')
            if not rate or rate <= 0:
                self.add_error('exchange_rate', f'Enter how many {cur} make 1 {self.project_currency}.')
                return data
            amount = (paid / rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            if amount <= 0:
                self.add_error('exchange_rate', 'That rate makes the amount zero.')
                return data
        self.instance.amount = amount
        return data


class JointPaymentForm(_ConvertedForm):
    class Meta:
        model = JointPayment
        fields = ['kind', 'purpose', 'paid_currency', 'paid_amount', 'exchange_rate', 'payment_date', 'method',
                  'reference', 'invoice', 'notes', 'receipt']
        widgets = {'payment_date': DATE}
        labels = {'kind': 'Who paid whom'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['purpose'].required = False
        # A cancelled or draft invoice can't be paid, but keep one already linked so an edit doesn't drop it.
        # A combined invoice is offered on every project it has a line for.
        self.fields['invoice'].queryset = JointInvoice.touching([self.project]).filter(
            Q(status='sent') | Q(pk=self.instance.invoice_id))
        if self.instance._state.adding and not self.is_bound and self.project.is_fixed:
            self.initial['kind'] = 'partner_to_ralfiz'

    def clean(self):
        data = super().clean()
        if not data.get('purpose'):
            data['purpose'] = 'development'
        if data.get('invoice') and data.get('kind') not in ('partner_to_ralfiz', 'client_to_ralfiz'):
            self.add_error('invoice', 'Only money paid to Ralfiz can settle an invoice.')
        return data


class JointExpenseForm(_ConvertedForm):
    class Meta:
        model = JointExpense
        fields = ['description', 'paid_currency', 'paid_amount', 'exchange_rate', 'expense_date', 'paid_by',
                  'receipt']
        widgets = {'expense_date': DATE}


class JointUpdateForm(_Styled):
    class Meta:
        model = JointUpdate
        fields = ['message']
        widgets = {'message': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Write an update…'})}
        labels = {'message': ''}


class CombinedPaymentForm(forms.Form):
    """One payment from the partner against a combined invoice.

    The amount for each project is in the partner's currency; it becomes one
    JointPayment per project, because each project's money() needs its own.
    """
    payment_date = forms.DateField(widget=DATE, initial=timezone.localdate)
    method = forms.ChoiceField(choices=JointPayment.METHOD_CHOICES, initial='bank_transfer')
    paid_currency = forms.ChoiceField(label='Paid in')
    exchange_rate = forms.DecimalField(required=False, max_digits=14, decimal_places=4, min_value=0,
                                       widget=forms.NumberInput(attrs={'step': '0.0001', 'min': '0'}))
    purpose = forms.ChoiceField(choices=JointPayment.PURPOSE_CHOICES, initial='development', label='Payment for')
    reference = forms.CharField(max_length=120, required=False, help_text='Transaction / cheque number')
    notes = forms.CharField(max_length=255, required=False)
    receipt = forms.FileField(required=False, help_text='Kept on the first project\'s payment.')

    def __init__(self, *args, partner, rows, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import CURRENCY_CHOICES
        self.cur = cur = partner.currency
        self.rows = rows
        f = self.fields
        f['paid_currency'].choices = [c for c in CURRENCY_CHOICES if c[0]]
        f['paid_currency'].initial = cur
        f['exchange_rate'].label = f'Rate (paid currency per 1 {cur})'
        f['exchange_rate'].help_text = f'e.g. 23.45 if 1 {cur} = 23.45 INR. Ignored when paid in {cur}.'
        for row in rows:
            p = row['project']
            f[f'p_{p.pk}'] = forms.DecimalField(
                label=p.title, required=False, max_digits=14, decimal_places=2, min_value=0,
                initial=row['due'], widget=forms.NumberInput(attrs={'step': '0.01', 'min': '0', 'data-share': '1'}))
            row['field_name'] = f'p_{p.pk}'
        for field in f.values():
            field.widget.attrs.setdefault('class', 'form-control')

    def amount_fields(self):
        return [self[r['field_name']] for r in self.rows]

    def clean(self):
        data = super().clean()
        total = Decimal('0')
        for row in self.rows:
            name = row['field_name']
            amount = data.get(name) or Decimal('0')
            if amount > row['due']:
                self.add_error(name, f'Only {self.cur} {row["due"]:,.2f} is left to pay on this invoice for this project.')
            total += amount
        if total <= 0:
            raise forms.ValidationError('Enter an amount for at least one project.')
        if data.get('paid_currency') == self.cur:
            data['exchange_rate'] = Decimal('1')
        elif data.get('paid_currency') and not (data.get('exchange_rate') or 0) > 0:
            self.add_error('exchange_rate', f'Enter how many {data["paid_currency"]} make 1 {self.cur}.')
        data['total'] = total
        return data
