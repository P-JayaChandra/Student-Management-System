from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from apps.academics.models import Student,Attendance,Mark
@login_required
def attendance_csv(request):
    import csv
    response=HttpResponse(content_type="text/csv")
    response["Content-Disposition"]='attachment; filename="attendance_report.csv"'
    writer=csv.writer(response); writer.writerow(["Roll number","Student","Subject","Date","Present"])
    for a in Attendance.objects.select_related("student__user","subject"):
        writer.writerow([a.student.roll_number,a.student.user.get_full_name(),a.subject.name,a.date,a.present])
    return response
@login_required
def results_csv(request):
    import csv
    response=HttpResponse(content_type="text/csv")
    response["Content-Disposition"]='attachment; filename="results_report.csv"'
    writer=csv.writer(response); writer.writerow(["Roll number","Student","Exam","Marks","Grade"])
    qs=Mark.objects.select_related("student","student__user","examination")
    if request.user.role=="STUDENT": qs=qs.filter(student__user=request.user)
    for m in qs: writer.writerow([m.student.roll_number,m.student.user.get_full_name(),m.examination.title,m.score,m.grade()])
    return response
