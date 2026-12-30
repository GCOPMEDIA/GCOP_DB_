"""Saves the app's real pages as HTML, from a temporary test database with made-up people."""
import os, re, sys
from datetime import timedelta, date
sys.path.insert(0, os.getcwd()); os.environ["PART"]="video"; os.environ["DJANGO_SETTINGS_MODULE"]="split_settings"
import django; django.setup()
from django.conf import settings
from django.test.utils import get_runner, setup_test_environment
from django.contrib.auth.models import Group, User
from django.test import Client
from django.utils import timezone
out=os.path.join(os.path.dirname(os.path.abspath(__file__)),"pages")
setup_test_environment(); runner=get_runner(settings)(verbosity=0, interactive=False); old=runner.setup_databases()
try:
    from GCOP_.models import *
    from GCOP_ import online, access
    from GCOP_.forms import group_choices
    mt,_=[Branches.objects.create(branch_name=b) for b in ("Mercy Temple","Shalom Temple")]
    for n,g in group_choices: Groups.objects.create(group_id=int(n),group_name=g)
    now=timezone.now().replace(hour=9,minute=5,second=0,microsecond=0)
    sunday=now-timedelta(days=(now.weekday()+1)%7 or 7)
    first=["Ama","Kofi","Esi","Yaw","Abena","Kwame","Akua","Kojo","Efua","Kwesi","Adjoa","Yaa"]; last=["Sample","Example","Demo"]
    people=[]
    for i,f in enumerate(first):
        people.append(Member.objects.create(f_name=last[i%3],l_name=f,phone_number=f"020 000 00{i+1:02}",emergency_num=f"020 000 01{i+1:02}",nxt_of_kin=f"{first[(i+3)%12]} {last[i%3]}",gender="female" if i%2==0 else "male",
            marital_status="single",hometown="Sample Town",address="GA-000-0000",occupation="Teacher",date_of_birth=date(1990,1,1+i),date_joined=date(2020,1,1),church_branch=mt,registered_by="Sample Admin",baptism_status=True,baptist_at_gcop=True,history="Sample text",created_at=now-timedelta(days=200-i)))
        Joinedgroups.objects.create(member=people[-1],group_id=[3,5,11][i%3])
    for week in range(12):
        for i,m in enumerate(people):
            if i in (2,5,8) and week<(5,7,9)[(2,5,8).index(i)]: continue
            if (i+week)%6==5: continue
            Attendance.objects.create(member=m,scanned_at=sunday-timedelta(days=7*week)+timedelta(minutes=3*i))
    for m in [people[i] for i in (0,1,3,4,6)]: Attendance.objects.create(member=m,scanned_at=now+timedelta(minutes=m.pk))
    MemberChange.objects.create(member_id=people[0].pk,member_name="Sample Ama",changed_by="sample.admin",action="Edited details",changed_at=now,changes=[["Phone number","020 000 0099","020 000 0001"]])
    names=list(access.GROUP_PAGES)+["QR ADMINS MT"]
    for g in names: Group.objects.create(name=g)
    boss=User.objects.create_user("sample.admin",password="x",first_name="Sample",last_name="Admin",is_staff=True,is_superuser=True)
    helper=User.objects.create_user("ama.helper",password="x",first_name="Ama",last_name="Helper"); scan=User.objects.create_user("kofi.scanner",password="x",first_name="Kofi",last_name="Scanner")
    online._seen.clear()
    for u in (helper,scan): c=Client(); c.force_login(u); c.get("/dashboard/")
    c=Client(); c.force_login(boss)
    att="/attendance-list/"; from GCOP_.attendance_list import shortcuts
    urls={"dashboard":"/dashboard/","register":"/user_form","find":"/search_member/?f_name=Sample&l_name=&phone_num=","member":f"/print_preview/{people[0].pk}","scan":"/save_qr/","attendance":"/attendance-today/",
      "attlist":att,"stopped":att+"?"+shortcuts()[3][1],"adminuser":f"/admin/auth/user/{helper.pk}/change/","memberlist":"/member-list/"}
    for name,u in urls.items():
        r=c.get(u); assert r.status_code==200,(name,r.status_code)
        h=r.content.decode(); h=re.sub(r"<script\b.*?</script>","",h,flags=re.S); h=re.sub(r"<noscript\b.*?</noscript>","",h,flags=re.S)
        h=re.sub(r'name="csrfmiddlewaretoken" value="[^"]*"','name="x"',h); h=re.sub(r'\son\w+="[^"]*"','',h)
        h=h.replace("<html","<html data-theme=\"light\"",1)
        open(f"{out}/{name}.html","w",encoding="utf-8").write(h); print(name,len(h))
    import qrcode; qrcode.make("GCOP-000000",border=1).save(out+"/qr.png")
finally: runner.teardown_databases(old)
