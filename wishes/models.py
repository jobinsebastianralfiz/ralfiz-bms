"""Season greetings for clients: one greeting, a private link per client.

Each link carries a long random token, so links cannot be guessed or listed, and the
page shows nothing but the client's name and our message.
"""
import secrets
import uuid

from django.db import models
from django.utils import timezone


def new_token():
    # 12 characters, 72 random bits: short enough for a neat link, far too many to guess
    # (and wrong guesses are throttled). Older 24-character links keep working.
    return secrets.token_urlsafe(9)


class Wish(models.Model):
    THEME_CHOICES = [('christmas', 'Christmas night (snow, glowing tree)')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=80, default='Merry Christmas')
    message = models.TextField(
        max_length=900,
        default='Thank you for trusting us with your work this year. Every project we built together taught us '
                'something, and we are grateful to have you with us.\n\nMay this Christmas bring peace, joy and '
                'warm moments with the people you love, and may the new year bring you growth and success.')
    message_friend = models.TextField(
        'Message for friends and well-wishers', max_length=900,
        default='Thank you for being such a warm part of our journey this year. Your kind words, support and good '
                'wishes have meant more to us than you know.\n\nMay this Christmas fill your home with peace, '
                'laughter and love, and may the new year bring you good health, happiness and every success.')
    message_staff = models.TextField(
        'Message for staff', max_length=900,
        default='Thank you for all the hard work, ideas and care you gave this year. Everything we built, we built '
                'together, and we are proud to have you on the team.\n\nMay this Christmas bring you rest, joy and '
                'time with the people you love, and may the new year bring you growth and many new wins.')
    message_intern = models.TextField(
        'Message for interns', max_length=900, blank=True,
        default='Thank you for the curiosity, effort and energy you brought to Ralfiz this year. It has been a joy '
                'to watch you learn, build and grow with us.\n\nMay this Christmas bring you rest and happy moments '
                'with your family, and may the new year bring you new skills, confidence and great opportunities.')
    message_student = models.TextField(
        'Message for project students', max_length=900, blank=True,
        default='Thank you for choosing Ralfiz for your academic project. Watching your idea turn into working '
                'software has been a joy for our whole team.\n\nMay this Christmas bring you peace and happy '
                'moments with your family, and may the new year bring you top marks, new skills and a bright start '
                'to your career.')
    message_former = models.TextField(
        'Message for former staff, interns and students', max_length=900, blank=True,
        default='It was a real pleasure to have you with us at Ralfiz. The work you did and the time we shared are '
                'still a part of who we are today, and we often think of you.\n\nMay this Christmas bring you peace, '
                'joy and warm moments with the people you love, and may the new year bring you every success on '
                'the road ahead.')
    sign_off = models.CharField(max_length=120, default='With warm wishes, Team Ralfiz Technologies')
    theme = models.CharField(max_length=20, choices=THEME_CHOICES, default='christmas')
    show_video = models.BooleanField(
        'Show the Christmas video', default=True,
        help_text='The 30-second video plays when they open the card, then the card appears. They can skip it or watch it again.')
    whatsapp_text = models.CharField(
        max_length=400, default='Dear {name}, we made a small Christmas wish just for you 🎄 Open it here: {link}',
        help_text='Sent with the WhatsApp button. {name} and {link} are filled in for each client.')
    ends_on = models.DateField('Links work until', help_text='After this day the link shows a short thank-you instead.')
    contact_line = models.CharField(
        max_length=200, default='Have a project in mind? Websites, mobile apps and business software. Talk to us.',
        help_text='Shown above our phone, email and website at the bottom of the card. Blank hides the contact box.',
        blank=True)
    website = models.CharField(max_length=120, default='ralfiz.com', blank=True)
    instagram = models.CharField(max_length=60, blank=True, help_text='Optional, without @.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def opened_count(self):
        return sum(1 for link in self.links.all() if link.opens)

    def message_for(self, kind, former=False):
        """Clients (and the general link) get the work message; friends, our team and people who left get their own."""
        if former and self.message_former.strip():
            return self.message_former.strip()
        text = {'friend': self.message_friend, 'staff': self.message_staff,
                'intern': self.message_intern, 'student': self.message_student}.get(kind, '')
        return text.strip() or self.message

    @property
    def is_over(self):
        return timezone.localdate() > self.ends_on


class WishLink(models.Model):
    """One private link: for a client, a staff member, a friend, or a general one to share anywhere."""
    KIND_CHOICES = [('client', 'Client'), ('staff', 'Staff'), ('intern', 'Intern'), ('student', 'Project student'),
                    ('friend', 'Friend'), ('general', 'General link')]
    TEAM_KINDS = ('staff', 'intern', 'student')  # our own people: no 'work with us' box on their card
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default='friend')
    phone = models.CharField(max_length=20, blank=True, help_text='WhatsApp number, for the send button.')
    former = models.BooleanField(default=False, help_text='Used to work or study with us; gets the former message.')
    wish = models.ForeignKey(Wish, on_delete=models.CASCADE, related_name='links')
    client = models.ForeignKey('core.Client', on_delete=models.CASCADE, null=True, blank=True, related_name='wish_links')
    name = models.CharField(max_length=120, blank=True, help_text='Shown as "Dear …". Blank = no name.')
    token = models.CharField(max_length=40, unique=True, default=new_token, editable=False)
    opens = models.PositiveIntegerField(default=0)
    first_opened_at = models.DateTimeField(null=True, blank=True)
    last_opened_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['wish', 'client'], name='one_wish_link_per_client')]

    @property
    def was_sent(self):
        """Marked sent, or opened (a copied link that was opened must have reached them)."""
        return bool(self.sent_at or self.opens)

    def __str__(self):
        return f'{self.wish} → {self.name or "everyone"}'
