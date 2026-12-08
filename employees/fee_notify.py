"""Who hears about fee payment screenshots: the owners when an intern sends one,
the intern when it is verified (with the receipt) or rejected. Each one is an
in-app/portal notification plus a phone push. A failed alert never blocks the save."""
import logging

from django.urls import reverse

logger = logging.getLogger(__name__)


def _rupees(amount):
    return f'₹{amount:,.2f}'.replace('.00', '')


def _send(employee, title, body, data):
    from .models import Notification
    from .utils import send_push_notification
    Notification.objects.create(employee=employee, title=title, body=body, notification_type='general', data=data)
    send_push_notification(employee, title, body, {k: str(v) for k, v in data.items()})


def notify_proof_uploaded(proof):
    """Owners/partners: an intern says they paid. Opens the employee's fee card."""
    try:
        from .models import Employee
        emp = proof.employee
        title = f'{emp.full_name} paid the internship fee'
        body = (f'{_rupees(proof.amount)} for {proof.month:%B %Y}'
                + (f' · ref {proof.reference}' if proof.reference else '') + '. Check the screenshot and verify.')
        data = {'kind': 'fee_proof', 'employee_id': str(emp.pk), 'proof_id': str(proof.pk),
                'url': reverse('emp_employee_detail', args=[emp.pk]) + '#fees'}
        for owner in Employee.objects.filter(status='active', role__in=('owner', 'partner')):
            _send(owner, title, body, data)
    except Exception:  # noqa: BLE001
        logger.exception('Could not tell the owners about fee proof %s', proof.pk)


def notify_verified(proof, request=None):
    """The intern: payment verified, here is the receipt."""
    try:
        p = proof.payment
        link = p.receipt_path()
        if request is not None:
            link = request.build_absolute_uri(link)
        _send(proof.employee, 'Payment verified',
              f'We received {_rupees(p.amount)} for your {p.month:%B %Y} fee. Receipt {p.receipt_number} is ready.',
              {'kind': 'fee_receipt', 'receipt_url': link, 'receipt_number': p.receipt_number,
               'pdf_url': reverse('fee_receipt_pdf', args=[p.token])})
    except Exception:  # noqa: BLE001
        logger.exception('Could not tell the intern about verified proof %s', proof.pk)


def notify_rejected(proof):
    """The intern: we could not match the payment; why, and to send it again."""
    try:
        reason = proof.reject_reason or 'We could not find this payment.'
        _send(proof.employee, 'Payment not verified',
              f'Your screenshot for {_rupees(proof.amount)} ({proof.month:%B %Y}) was not accepted: {reason} '
              'Please check and upload it again from My fees.',
              {'kind': 'fee_rejected', 'proof_id': str(proof.pk)})
    except Exception:  # noqa: BLE001
        logger.exception('Could not tell the intern about rejected proof %s', proof.pk)
