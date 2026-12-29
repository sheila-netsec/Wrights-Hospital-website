from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from core.audit import record_security_event
from core.models import Invoice, LabTest, PatientAccount, Prescription, VisitNote
from core.permissions import staff_role_required


class PatientChoice(forms.ModelChoiceField):
    def label_from_instance(self, account):
        return f"{account.user.get_full_name()} ({account.user.username})"


def form_for(model, fields, data):
    form_class = forms.modelform_factory(model, fields=["patient", *fields])
    form = form_class(data, prefix=model.__name__.lower())
    form.fields["patient"] = PatientChoice(
        queryset=PatientAccount.objects.select_related("user")
    )
    return form


def workspace(request, role, creates, rows):
    """creates: (heading, model, fields). rows: list of dicts to show."""
    forms_shown = []
    for heading, model, fields in creates:
        sent = request.method == "POST" and request.POST.get("create") == model.__name__
        form = form_for(model, fields, request.POST if sent else None)
        if sent and form.is_valid():
            item = form.save()
            record_security_event(f"care.{model.__name__.lower()}_created", actor=request.user,
                                  target_type=model.__name__, target_id=item.pk)
            messages.success(request, "Saved.")
            return redirect(request.path)
        forms_shown.append((heading, model.__name__, form))
    query = request.GET.get("q", "").strip()
    if query:
        rows = [r for r in rows if query.lower() in r["patient"].lower()]
    rows.sort(key=lambda r: r["date"], reverse=True)
    record_security_event("access.care_workspace", actor=request.user, target_type=role)
    return render(request, "core/care.html", {"role": role, "forms": forms_shown, "rows": rows, "query": query})


def update(request, model, filters, changes):
    item = get_object_or_404(model, pk=request.POST.get("item") or 0, **filters)
    for name, value in changes.items():
        setattr(item, name, value)
    item.save()
    record_security_event(f"care.{model.__name__.lower()}_updated", actor=request.user,
                          target_type=model.__name__, target_id=item.pk)
    return redirect(request.path)


def row(item, text, **extra):
    return {"pk": item.pk, "patient": item.patient.user.get_full_name(), "date": item.created_at, "kind": item._meta.verbose_name.capitalize(), "text": text, **extra}


@staff_role_required("doctor")
def doctor_workspace(request):
    if request.method == "POST" and "item" in request.POST:
        return update(request, LabTest, {"released": False, "result__gt": ""}, {"released": True})
    rows = [row(t, f"{t.test}: {t.result or 'waiting for the lab'}",
                button="Release to patient" if t.result and not t.released else "")
            for t in LabTest.objects.select_related("patient__user")]
    rows += [row(n, n.note) for n in VisitNote.objects.select_related("patient__user")]
    return workspace(request, "Doctor", [
        ("Write a visit note", VisitNote, ["note", "shared"]),
        ("Order a lab test", LabTest, ["test"]),
        ("Prescribe", Prescription, ["details"]),
    ], rows)


@staff_role_required("lab")
def lab_workspace(request):
    if request.method == "POST":
        result = request.POST.get("result", "").strip()
        if not result:
            return redirect(request.path)
        return update(request, LabTest, {"released": False}, {"result": result})
    rows = [row(t, f"{t.test}: {t.result or 'no result yet'}",
                button="" if t.released else "Save result", result_box=not t.released)
            for t in LabTest.objects.select_related("patient__user")]
    return workspace(request, "Laboratory", [], rows)


@staff_role_required("pharmacy")
def pharmacy_workspace(request):
    if request.method == "POST":
        return update(request, Prescription, {"dispensed": False}, {"dispensed": True})
    rows = [row(p, p.details, button="" if p.dispensed else "Mark dispensed",
                status="Dispensed" if p.dispensed else "Waiting")
            for p in Prescription.objects.select_related("patient__user")]
    return workspace(request, "Pharmacy", [], rows)


@staff_role_required("finance")
def finance_workspace(request):
    if request.method == "POST" and "item" in request.POST:
        return update(request, Invoice, {"paid": False}, {"paid": True})
    rows = [row(i, f"{i.item}: KES {i.amount}", button="" if i.paid else "Mark paid",
                status="Paid" if i.paid else "Unpaid")
            for i in Invoice.objects.select_related("patient__user")]
    return workspace(request, "Finance", [("New invoice", Invoice, ["item", "amount"])], rows)
