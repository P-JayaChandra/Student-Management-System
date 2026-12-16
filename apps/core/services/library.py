"""Library issue, return, availability and fine workflows."""
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.operations.models import Book, BookLoan

@transaction.atomic
def issue_book(*, book, student, issued_on, due_on, fine_per_day=2):
    book = Book.objects.select_for_update().get(pk=book.pk)
    if book.available_copies < 1:
        raise ValidationError("No copies are currently available.")
    if due_on <= issued_on:
        raise ValidationError("Due date must be after issue date.")
    active = BookLoan.objects.filter(student=student, returned_on__isnull=True).count()
    if active >= 5:
        raise ValidationError("Student has reached the active-loan limit.")
    loan = BookLoan.objects.create(book=book, student=student, issued_on=issued_on,
                                   due_on=due_on, fine_per_day=fine_per_day)
    book.available_copies -= 1
    book.save(update_fields=["available_copies"])
    return loan

@transaction.atomic
def return_book(loan, returned_on=None):
    loan = BookLoan.objects.select_for_update().select_related("book").get(pk=loan.pk)
    if loan.returned_on:
        raise ValidationError("This loan has already been returned.")
    loan.returned_on = returned_on or timezone.localdate()
    loan.save(update_fields=["returned_on"])
    book = Book.objects.select_for_update().get(pk=loan.book_id)
    book.available_copies += 1
    if book.available_copies > book.total_copies:
        raise ValidationError("Inventory count would exceed total copies.")
    book.save(update_fields=["available_copies"])
    return loan

def overdue_loans(as_of=None):
    as_of = as_of or timezone.localdate()
    return BookLoan.objects.filter(returned_on__isnull=True, due_on__lt=as_of).select_related("book", "student")
