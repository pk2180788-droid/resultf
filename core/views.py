from django.contrib.auth.models import User
from django.shortcuts import render,redirect,get_object_or_404
from django.contrib.auth import authenticate,login,logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.db.models import Q
from .models import Student,Subject,Exam,Mark,Profile,TeacherAssignment,grade_for
from .forms import StudentForm,SubjectForm,ExamForm,MarkForm,AccountForm,AssignmentForm
from openpyxl import Workbook
from reportlab.pdfgen import canvas
from io import BytesIO

def role(user):
 if user.is_superuser: return 'admin'
 try: return user.profile.role
 except Profile.DoesNotExist: return 'student'
def login_view(request):
 if request.method=='POST':
  u=authenticate(request,username=request.POST.get('username'),password=request.POST.get('password'))
  if u: login(request,u); return redirect('dashboard')
  messages.error(request,'Invalid username or password.')
 return render(request,'core/login.html')
@login_required
def logout_view(request): logout(request); return redirect('login')
@login_required
def dashboard(request):
 r=role(request.user)
 if r=='student':
  student=Student.objects.filter(user=request.user).first()
  if not student:
   # Avoid crashing when a student account has not yet been linked to a Student record.
   return render(request,'core/student_dashboard.html',{'student':None,'marks':[],'percentage':0,'grade':'—','status':'Pending'})
  ms=Mark.objects.filter(student=student).select_related('subject','exam'); total=sum(m.marks_obtained for m in ms); maximum=sum(m.max_marks for m in ms); pct=round(total/maximum*100,2) if maximum else 0
  return render(request,'core/student_dashboard.html',{'student':student,'marks':ms,'percentage':pct,'grade':grade_for(pct),'status':'Pass' if pct>=40 else 'Fail'})
 if r=='teacher':
  assigned=TeacherAssignment.objects.filter(teacher=request.user).select_related('subject'); subs=[a.subject for a in assigned]; marks=Mark.objects.filter(subject__in=subs).select_related('student','subject','exam')
  return render(request,'core/teacher_dashboard.html',{'assignments':assigned,'marks':marks,'students':Student.objects.filter(class_name__in=[a.class_name for a in assigned if a.class_name]).distinct(),'total_students':Student.objects.filter(class_name__in=[a.class_name for a in assigned if a.class_name]).distinct().count(),'total_subjects':len(subs),'total_exams':Exam.objects.filter(class_name__in=[a.class_name for a in assigned if a.class_name]).count(),'total_marks':marks.count()})
 marks=Mark.objects.select_related('student','subject','exam'); students=Student.objects.count(); subjects=Subject.objects.count(); exams=Exam.objects.count(); teachers=Profile.objects.filter(role='teacher').count()
 all_marks=list(marks); avg=round(sum(m.percentage() for m in all_marks)/len(all_marks),2) if all_marks else 0
 rows=[]
 for st in Student.objects.all():
  sm=[m for m in all_marks if m.student_id==st.id]
  if sm:
   total=sum(m.marks_obtained for m in sm); maximum=sum(m.max_marks for m in sm); pct=round(total/maximum*100,1) if maximum else 0
   rows.append({'student':st,'total':total,'maximum':maximum,'percent':pct,'grade':grade_for(pct),'status':'Pass' if pct>=40 else 'Fail'})
 rows.sort(key=lambda x:x['student'].created_at,reverse=True)
 grade_counts={g:0 for g in ['A+','A','B','C','D','E','F']}
 for x in rows: grade_counts[x['grade']]+=1
 passed=sum(1 for x in rows if x['status']=='Pass'); failed=len(rows)-passed; pass_rate=round(passed/len(rows)*100) if rows else 0
 return render(request,'core/dashboard.html',{'total_students':students,'total_subjects':subjects,'total_exams':exams,'total_teachers':teachers,'avg':avg,'total_marks':len(all_marks),'recent':rows[:5],'grade_counts':grade_counts,'passed':passed,'failed':failed,'pass_rate':pass_rate,'top_students':[],'weak_students':[],'subject_labels':[],'subject_values':[]})

def admin_only(view):
 def wrapped(request,*args,**kwargs):
  if role(request.user)!='admin': messages.error(request,'Admin access required.'); return redirect('dashboard')
  return view(request,*args,**kwargs)
 return login_required(wrapped)
def teacher_allowed_subjects(user): return Subject.objects.filter(teacherassignment__teacher=user).distinct()
@login_required
@admin_only
def accounts(request):
 form=AccountForm(request.POST or None)
 if form.is_valid():
  d=form.cleaned_data
  if User.objects.filter(username=d['username']).exists(): form.add_error('username','Username already exists.')
  else:
   u=User.objects.create_user(d['username'],d['email'],d['password']); u.first_name=d['full_name']; u.save(); Profile.objects.filter(user=u).update(role=d['role'],roll_number=d['roll_number'],class_name=d['class_name'])
   if d['role']=='student': Student.objects.create(user=u,roll_number=d['roll_number'],full_name=d['full_name'],email=d['email'],class_name=d['class_name'])
   messages.success(request,'Account created.'); return redirect('accounts')
 return render(request,'core/accounts.html',{'form':form,'users':User.objects.filter(profile__role__in=['teacher','student']).select_related('profile')})
@login_required
@admin_only
def assignments(request):
 form=AssignmentForm(request.POST or None)
 if form.is_valid(): form.save(); messages.success(request,'Subject assigned.'); return redirect('assignments')
 return render(request,'core/assignments.html',{'form':form,'assignments':TeacherAssignment.objects.select_related('teacher','subject')})
@login_required
def students(request):
 if role(request.user)=='teacher': return redirect('dashboard')
 q=request.GET.get('q',''); data=Student.objects.filter(Q(full_name__icontains=q)|Q(roll_number__icontains=q)); return render(request,'core/students.html',{'students':data.order_by('full_name'),'q':q})
@login_required
def student_add(request):
 if role(request.user)!='admin': return redirect('dashboard')
 f=StudentForm(request.POST or None)
 if f.is_valid(): f.save(); messages.success(request,'Student added.'); return redirect('students')
 return render(request,'core/student_form.html',{'form':f,'heading':'Add Student'})
@login_required
def student_edit(request,pk):
 if role(request.user)!='admin': return redirect('dashboard')
 obj=get_object_or_404(Student,pk=pk); f=StudentForm(request.POST or None,instance=obj)
 if f.is_valid(): f.save(); return redirect('students')
 return render(request,'core/student_form.html',{'form':f,'heading':'Edit Student'})
@login_required
def student_delete(request,pk):
 if role(request.user)!='admin': return redirect('dashboard')
 get_object_or_404(Student,pk=pk).delete(); return redirect('students')
@login_required
def subjects(request):
 if role(request.user)=='teacher': data=teacher_allowed_subjects(request.user); return render(request,'core/subjects.html',{'subjects':data,'form':None})
 if role(request.user)!='admin': return redirect('dashboard')
 f=SubjectForm(request.POST or None)
 if f.is_valid(): f.save(); return redirect('subjects')
 return render(request,'core/subjects.html',{'subjects':Subject.objects.all(),'form':f})
@login_required
def exams(request):
 if role(request.user)!='admin': return redirect('dashboard')
 f=ExamForm(request.POST or None)
 if f.is_valid(): f.save(); return redirect('exams')
 return render(request,'core/exams.html',{'exams':Exam.objects.all(),'form':f})
@login_required
def marks(request):
 r=role(request.user); f=MarkForm(request.POST or None)
 if r=='teacher':
  f.fields['subject'].queryset=teacher_allowed_subjects(request.user)
  if f.fields['subject'].queryset.exists(): f.fields['student'].queryset=Student.objects.all()
 elif r!='admin': return redirect('dashboard')
 if f.is_valid():
  d=f.cleaned_data
  if d['marks_obtained']>d['max_marks']: f.add_error('marks_obtained','Cannot exceed maximum marks.')
  elif r=='teacher' and not teacher_allowed_subjects(request.user).filter(pk=d['subject'].pk).exists(): f.add_error('subject','Subject not assigned.')
  else: f.save(); return redirect('marks')
 queryset=Mark.objects.select_related('student','subject','exam')
 if r=='teacher': queryset=queryset.filter(subject__in=teacher_allowed_subjects(request.user))
 return render(request,'core/marks.html',{'marks':queryset.order_by('-id'),'form':f,'can_edit':r in ['admin','teacher']})
@login_required
def mark_delete(request,pk):
 if role(request.user) not in ['admin','teacher']: return redirect('dashboard')
 m=get_object_or_404(Mark,pk=pk)
 if role(request.user)=='teacher' and not teacher_allowed_subjects(request.user).filter(pk=m.subject_id).exists(): return redirect('marks')
 m.delete(); return redirect('marks')
@login_required
def results(request):
 if role(request.user)=='student': return redirect('dashboard')
 rows=[]
 qs=Student.objects.all()
 if role(request.user)=='teacher': qs=qs.filter(class_name__in=TeacherAssignment.objects.filter(teacher=request.user).values_list('class_name',flat=True))
 for s in qs:
  ms=Mark.objects.filter(student=s); total=sum(m.marks_obtained for m in ms); maximum=sum(m.max_marks for m in ms); p=round(total/maximum*100,2) if maximum else 0
  if ms.exists(): rows.append({'student':s,'total':total,'maximum':maximum,'percent':p,'grade':grade_for(p),'status':'Pass' if p>=40 else 'Fail','marks':ms})
 return render(request,'core/results.html',{'rows':rows})
def results_data():
 data=[]
 for s in Student.objects.all():
  ms=Mark.objects.filter(student=s); total=sum(m.marks_obtained for m in ms); maximum=sum(m.max_marks for m in ms); p=round(total/maximum*100,2) if maximum else 0
  if ms.exists(): data.append({'student':s,'total':total,'maximum':maximum,'percent':p,'grade':grade_for(p),'status':'Pass' if p>=40 else 'Fail'})
 return data
@login_required
def export_excel(request):
 if role(request.user)=='student': return redirect('dashboard')
 wb=Workbook(); ws=wb.active; ws.title='Results'; ws.append(['Roll','Name','Class','Total','Maximum','Percentage','Grade','Status'])
 for x in results_data(): ws.append([x['student'].roll_number,x['student'].full_name,x['student'].class_name,x['total'],x['maximum'],x['percent'],x['grade'],x['status']])
 out=BytesIO(); wb.save(out); response=HttpResponse(out.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'); response['Content-Disposition']='attachment; filename="results.xlsx"'; return response
@login_required
def export_pdf(request):
 if role(request.user)=='student': return redirect('dashboard')
 buf=BytesIO(); pdf=canvas.Canvas(buf); pdf.setTitle('Student Results'); pdf.drawString(45,800,'ResultFlow Student Result Report'); y=770
 for x in results_data():
  pdf.drawString(40,y,f"{x['student'].roll_number} | {x['student'].full_name} | {x['percent']}% | {x['grade']} | {x['status']}"); y-=20
  if y<55: pdf.showPage(); y=800
 pdf.save(); response=HttpResponse(buf.getvalue(),content_type='application/pdf'); response['Content-Disposition']='attachment; filename="results.pdf"'; return response
@login_required
def student_pdf(request):
 if role(request.user)!='student': return redirect('dashboard')
 s=get_object_or_404(Student,user=request.user); ms=Mark.objects.filter(student=s).select_related('subject','exam'); buf=BytesIO(); pdf=canvas.Canvas(buf); pdf.drawString(45,800,f'Result Report - {s.full_name}'); y=760
 for m in ms: pdf.drawString(45,y,f'{m.exam} | {m.subject} | {m.marks_obtained}/{m.max_marks} | {m.percentage():.1f}% | {m.grade()}'); y-=24
 pdf.save(); response=HttpResponse(buf.getvalue(),content_type='application/pdf'); response['Content-Disposition']='attachment; filename="my_result.pdf"'; return response
