"""Intern fee payments: HR records them on the employee page and sees everyone
at /hr/intern-fees/; each payment has a public receipt (HTML + PDF) the intern
gets on WhatsApp and in the staff portal."""
import logging
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .fee_models import FeePaymentProof, InternFeePayment, fee_schedule, month_start, pending_proofs
from .models import Employee

logger = logging.getLogger(__name__)


def _back(employee):
    return reverse('emp_employee_detail', args=[employee.pk]) + '#fees'


def fee_rows(show=''):
    """Everyone on a fee with their schedule, most overdue first. show='overdue' keeps
    only people with overdue months, 'due' only people who owe anything, 'all' keeps
    people who have left too."""
    people = (Employee.objects.filter(agreement_requests__status='accepted').distinct()
              .select_related('user').prefetch_related('agreement_requests', 'fee_payments'))
    rows = []
    for emp in people:
        schedule = fee_schedule(emp)
        if not schedule or schedule['fee'] is None:
            continue
        if show == 'overdue' and not schedule['overdue_months']:
            continue
        if show == 'due' and not schedule['outstanding']:
            continue
        if show != 'all' and emp.status != 'active' and not schedule['outstanding']:
            continue
        last = next((p for r in schedule['rows'] for p in r['payments'] if not p.is_waived), None)
        rows.append({'employee': emp, 's': schedule, 'last': last})
    rows.sort(key=lambda r: (-r['s']['overdue_months'], -r['s']['outstanding'], r['employee'].full_name))
    return rows


@login_required
@require_POST
def fee_record(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    post = request.POST
    try:
        year, month = (int(x) for x in (post.get('month') or '').split('-')[:2])
        month = date(year, month, 1)
    except (TypeError, ValueError):
        messages.error(request, 'Choose the month this payment is for.')
        return redirect(_back(employee))
    method = post.get('method') or 'upi'
    if method not in dict(InternFeePayment.METHOD_CHOICES):
        method = 'upi'
    try:
        amount = Decimal(post.get('amount') or '0')
    except InvalidOperation:
        amount = Decimal('-1')
    if method == 'waived':
        amount = Decimal('0')
    elif amount <= 0:
        messages.error(request, 'Enter the amount received.')
        return redirect(_back(employee))
    try:
        paid_on = date.fromisoformat(post.get('paid_on') or '') if post.get('paid_on') else timezone.localdate()
    except ValueError:
        paid_on = timezone.localdate()
    agreement = employee.agreed_agreement
    payment = InternFeePayment.objects.create(
        employee=employee, agreement=agreement if agreement and agreement.needs_payment else None,
        month=month, amount=amount, paid_on=paid_on, method=method,
        reference=(post.get('reference') or '').strip()[:100], notes=(post.get('notes') or '').strip()[:300],
        recorded_by=request.user)
    what = 'waived' if payment.is_waived else f'₹{amount:.2f}'.replace('.00', '') + ' recorded'
    messages.success(request, f'{month:%B %Y}: {what}. Receipt {payment.receipt_number}.')
    return redirect(reverse('emp_employee_detail', args=[employee.pk]) + f'?receipt={payment.pk}#fees')


@login_required
@require_POST
def fee_delete(request, payment_id):
    payment = get_object_or_404(InternFeePayment, pk=payment_id)
    employee = payment.employee
    number = payment.receipt_number
    payment.delete()
    messages.success(request, f'Receipt {number} deleted.')
    return redirect(_back(employee))


# ---------------------------------------------------------------- payment screenshots from interns

@login_required
def fee_proof_file(request, proof_id):
    """The screenshot itself, for staff checking it (kept in private storage)."""
    from django.http import FileResponse, Http404
    proof = get_object_or_404(FeePaymentProof, pk=proof_id)
    try:
        return FileResponse(proof.screenshot.open('rb'))
    except (FileNotFoundError, OSError):
        raise Http404('That screenshot is missing.')


@login_required
@require_POST
def fee_proof_read(request, proof_id):
    """Claude reads the screenshot; the JSON fills the Verify form and lists mismatches."""
    from django.http import JsonResponse
    from .fee_proof_ai import ProofAIError, compare, read_proof
    proof = get_object_or_404(FeePaymentProof.objects.select_related('employee'), pk=proof_id)
    try:
        found = read_proof(proof)
    except ProofAIError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:  # noqa: BLE001
        logger.exception('Reading fee proof %s failed', proof.pk)
        return JsonResponse({'error': 'Something went wrong reading the screenshot. Try again.'}, status=500)
    agreement = proof.employee.agreed_agreement
    expected_upi, expected_fee = '', None
    if agreement and agreement.needs_payment:
        expected_upi = agreement.payment_account().get('upi') or ''
        expected_fee = agreement.snapshot_fee
    return JsonResponse(compare(proof, found, expected_upi=expected_upi, expected_fee=expected_fee))


@login_required
@require_POST
def fee_proof_verify(request, proof_id):
    """It is in the bank: record the payment (numbered receipt) and tell the intern."""
    from .fee_notify import notify_verified
    proof = get_object_or_404(FeePaymentProof.objects.select_related('employee'), pk=proof_id)
    employee = proof.employee
    if proof.status != 'pending':
        messages.info(request, 'That screenshot was already checked.')
        return redirect(_back(employee))
    try:
        amount = Decimal(request.POST.get('amount') or proof.amount)
    except InvalidOperation:
        amount = proof.amount
    if amount <= 0:
        messages.error(request, 'Enter the amount that reached the account.')
        return redirect(_back(employee))
    try:
        paid_on = min(date.fromisoformat(request.POST.get('paid_on') or ''), timezone.localdate())
    except ValueError:
        paid_on = proof.paid_on
    reference = (request.POST.get('reference') or '').strip()[:100] or proof.reference
    agreement = employee.agreed_agreement
    payment = InternFeePayment.objects.create(
        employee=employee, agreement=agreement if agreement and agreement.needs_payment else None,
        month=proof.month, amount=amount, paid_on=paid_on, method='upi',
        reference=reference, notes='Verified from the intern\'s payment screenshot', recorded_by=request.user)
    proof.status, proof.payment = 'verified', payment
    proof.reviewed_by, proof.reviewed_at = request.user, timezone.now()
    proof.save(update_fields=['status', 'payment', 'reviewed_by', 'reviewed_at'])
    notify_verified(proof, request)
    messages.success(request, f'{proof.month:%B %Y}: ₹{amount:.2f}'.replace('.00', '')
                     + f' verified. Receipt {payment.receipt_number} sent to {employee.full_name} on the portal.')
    return redirect(reverse('emp_employee_detail', args=[employee.pk]) + f'?receipt={payment.pk}#fees')


@login_required
@require_POST
def fee_proof_reject(request, proof_id):
    from .fee_notify import notify_rejected
    proof = get_object_or_404(FeePaymentProof.objects.select_related('employee'), pk=proof_id)
    if proof.status == 'pending':
        proof.status = 'rejected'
        proof.reject_reason = (request.POST.get('reason') or '').strip()[:300] or 'We could not find this payment.'
        proof.reviewed_by, proof.reviewed_at = request.user, timezone.now()
        proof.save(update_fields=['status', 'reject_reason', 'reviewed_by', 'reviewed_at'])
        notify_rejected(proof)
        messages.success(request, f'Screenshot rejected. {proof.employee.full_name} has been told why.')
    return redirect(_back(proof.employee))


@login_required
def fee_overview(request):
    """Every intern on a fee, with this month's status and what is overdue."""
    show = request.GET.get('show', '')
    rows = fee_rows(show)
    month = month_start(timezone.localdate())
    totals = {
        'interns': len(rows),
        'paid_this_month': sum((r['s']['current']['paid'] for r in rows if r['s']['current']), Decimal('0')),
        'outstanding': sum((r['s']['outstanding'] for r in rows), Decimal('0')),
        'overdue_people': sum(1 for r in rows if r['s']['overdue_months']),
    }
    return render(request, 'hr/fee_overview.html', {'rows': rows, 'totals': totals, 'month': month, 'show': show,
                                                    'proofs': list(pending_proofs())})


# ---------------------------------------------------------------- receipts (public, by token)

def _receipt_context(payment, for_pdf=False):
    from .agreement_views import brand_letterhead, company_countersignature
    from .offer_models import _rupees
    from .agreement_models import rupees_in_words
    return {
        'p': payment, 'employee': payment.employee, 'for_pdf': for_pdf,
        'letterhead': brand_letterhead(), 'company': company_countersignature(for_pdf=for_pdf),
        'amount': _rupees(payment.amount), 'amount_words': rupees_in_words(payment.amount) if payment.amount else '',
        'pdf_url': reverse('fee_receipt_pdf', args=[payment.token]),
    }


def fee_receipt(request, token):
    payment = get_object_or_404(InternFeePayment.objects.select_related('employee__user'), token=token)
    return render(request, 'agreements/fee_receipt.html', _receipt_context(payment))


def render_receipt_pdf(payment, base_url=None):
    try:
        from weasyprint import HTML
    except Exception as exc:  # native libraries missing on a dev machine
        logger.warning('WeasyPrint unavailable for receipt: %s', exc)
        return None
    html = render_to_string('agreements/fee_receipt.html', _receipt_context(payment, for_pdf=True))
    try:
        return HTML(string=html, base_url=base_url).write_pdf()
    except Exception:
        logger.exception('Receipt PDF failed for %s', payment.pk)
        return None


def fee_receipt_pdf(request, token):
    payment = get_object_or_404(InternFeePayment.objects.select_related('employee__user'), token=token)
    pdf = render_receipt_pdf(payment, base_url=request.build_absolute_uri('/'))
    if pdf is None:
        return redirect('fee_receipt', token=token)
    resp = HttpResponse(pdf, content_type='application/pdf')
    name = payment.receipt_number.replace('/', '-')
    resp['Content-Disposition'] = f'inline; filename="Ralfiz-Receipt-{name}.pdf"'
    return resp
