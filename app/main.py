
import os, io, csv, calendar
from datetime import date, datetime
from typing import Optional
import pandas as pd
from fastapi import FastAPI, Request, Depends, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import create_engine, Column, Integer, String, Date, DateTime, Boolean, Float, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import jwt, JWTError

DATABASE_URL=os.getenv("DATABASE_URL","sqlite:///./sams.db")
SECRET_KEY=os.getenv("SECRET_KEY","CHANGE-ME-before-deployment")
engine=create_engine(DATABASE_URL, connect_args={"check_same_thread":False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal=sessionmaker(bind=engine,autoflush=False,autocommit=False)
Base=declarative_base()
pwd=CryptContext(schemes=["bcrypt"],deprecated="auto")
RATES={"Night":600,"Morning":400,"Noon":350}
SHIFTS={"Night","Morning","Noon","Off"}
LEAVES={"CL","SL","EL","LOP"}

class Employee(Base):
    __tablename__="employees"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,unique=True,index=True)
    name=Column(String)
    username=Column(String,unique=True,index=True)
    password_hash=Column(String)
    role=Column(String,default="Employee")
    manager_username=Column(String,default="manager")
    active=Column(Boolean,default=True)

class Roster(Base):
    __tablename__="roster"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,index=True)
    work_date=Column(Date,index=True)
    shift_type=Column(String)
    __table_args__=(UniqueConstraint("employee_id","work_date",name="uq_roster_day"),)

class Attendance(Base):
    __tablename__="attendance"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,index=True)
    work_date=Column(Date,index=True)
    login=Column(String,nullable=True)
    logout=Column(String,nullable=True)
    status=Column(String,nullable=True)
    __table_args__=(UniqueConstraint("employee_id","work_date",name="uq_att_day"),)

class LeaveRecord(Base):
    __tablename__="leaves"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,index=True)
    leave_date=Column(Date,index=True)
    leave_type=Column(String)
    __table_args__=(UniqueConstraint("employee_id","leave_date",name="uq_leave_day"),)

class Holiday(Base):
    __tablename__="holidays"
    id=Column(Integer,primary_key=True)
    holiday_date=Column(Date,unique=True,index=True)
    holiday_name=Column(String)

class ExceptionRecord(Base):
    __tablename__="exceptions"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,index=True)
    work_date=Column(Date,index=True)
    exception_type=Column(String)
    detail=Column(String)
    status=Column(String,default="Open")
    resolution=Column(String,nullable=True)
    created_at=Column(DateTime,default=datetime.utcnow)

class CompOff(Base):
    __tablename__="comp_offs"
    id=Column(Integer,primary_key=True)
    employee_id=Column(String,index=True)
    earned_date=Column(Date)
    reason=Column(String)
    status=Column(String,default="Pending")
    approved_by=Column(String,nullable=True)

class CalculationRun(Base):
    __tablename__="calculation_runs"
    id=Column(Integer,primary_key=True)
    month=Column(String,index=True)
    status=Column(String,default="Calculated")
    created_by=Column(String)
    created_at=Column(DateTime,default=datetime.utcnow)
    manager_by=Column(String,nullable=True)
    manager_at=Column(DateTime,nullable=True)
    hr_by=Column(String,nullable=True)
    hr_at=Column(DateTime,nullable=True)
    total_amount=Column(Float,default=0)

class DayResult(Base):
    __tablename__="day_results"
    id=Column(Integer,primary_key=True)
    run_id=Column(Integer,index=True)
    employee_id=Column(String,index=True)
    work_date=Column(Date)
    shift_type=Column(String,nullable=True)
    present=Column(Boolean,default=False)
    working_day=Column(Boolean,default=False)
    holiday_worked=Column(Boolean,default=False)
    weekly_off_worked=Column(Boolean,default=False)
    allowance=Column(Float,default=0)
    leave_type=Column(String,nullable=True)

Base.metadata.create_all(engine)
app=FastAPI(title="SAMS - Shift Allowance Management System")
app.add_middleware(SessionMiddleware,secret_key=SECRET_KEY,same_site="lax",https_only=False)
app.mount("/static",StaticFiles(directory="app/static"),name="static")
templates=Jinja2Templates(directory="app/templates")

def get_db():
    db=SessionLocal()
    try: yield db
    finally: db.close()

def seed():
    db=SessionLocal()
    if not db.query(Employee).filter_by(username="admin").first():
        demo=[
          ("ADMIN","HR Administrator","admin","Admin@123","HR/Admin","manager"),
          ("MGR001","Team Manager","manager","Manager@123","Manager","manager"),
          ("EMP001","Priyadharshini","emp001","Employee@123","Employee","manager"),
          ("EMP002","John","emp002","Employee@123","Employee","manager")]
        for eid,name,user,pw,role,mgr in demo:
            db.add(Employee(employee_id=eid,name=name,username=user,password_hash=pwd.hash(pw),role=role,manager_username=mgr))
        db.commit()
    db.close()
seed()

def current_user(request:Request, db:Session):
    uid=request.session.get("uid")
    if not uid: return None
    return db.query(Employee).filter_by(username=uid,active=True).first()

def require_user(request,db):
    u=current_user(request,db)
    if not u: raise HTTPException(401,"Login required")
    return u

def role_guard(u, *roles):
    if u.role not in roles: raise HTTPException(403,"You do not have permission for this action")

def page(request,db,template,**kwargs):
    u=current_user(request,db)
    return templates.TemplateResponse(template,{"request":request,"user":u,**kwargs})

@app.get("/",response_class=HTMLResponse)
def home(request:Request,db:Session=Depends(get_db)):
    if not current_user(request,db): return RedirectResponse("/login",303)
    return RedirectResponse("/dashboard",303)

@app.get("/login",response_class=HTMLResponse)
def login_page(request:Request,db:Session=Depends(get_db)):
    return page(request,db,"login.html",error=None)

@app.post("/login")
def login(request:Request,username:str=Form(...),password:str=Form(...),db:Session=Depends(get_db)):
    u=db.query(Employee).filter_by(username=username,active=True).first()
    if not u or not pwd.verify(password,u.password_hash):
        return page(request,db,"login.html",error="Invalid username or password")
    request.session["uid"]=u.username
    return RedirectResponse("/dashboard",303)

@app.get("/logout")
def logout(request:Request):
    request.session.clear()
    return RedirectResponse("/login",303)

def latest_month():
    return date.today().strftime("%Y-%m")

@app.get("/dashboard",response_class=HTMLResponse)
def dashboard(request:Request,month:str= latest_month(),db:Session=Depends(get_db)):
    u=require_user(request,db)
    if u.role=="Employee":
        emp=u
        run=db.query(CalculationRun).filter_by(month=month).order_by(CalculationRun.id.desc()).first()
        rows=db.query(DayResult).filter_by(run_id=run.id,employee_id=emp.employee_id).all() if run else []
        sums={"working":sum(x.working_day for x in rows),"holiday":sum(x.holiday_worked for x in rows),
              "Night":sum(x.shift_type=="Night" and x.present for x in rows),
              "Morning":sum(x.shift_type=="Morning" and x.present for x in rows),
              "Noon":sum(x.shift_type=="Noon" and x.present for x in rows),
              "allowance":sum(x.allowance for x in rows)}
        leaves={t:db.query(LeaveRecord).filter_by(employee_id=emp.employee_id,leave_type=t).filter(LeaveRecord.leave_date.like(f"{month}%")).count() for t in LEAVES}
        comp=db.query(CompOff).filter_by(employee_id=emp.employee_id,status="Approved").count()
        pending=db.query(CompOff).filter_by(employee_id=emp.employee_id,status="Pending").count()
        return page(request,db,"employee.html",month=month,emp=emp,sums=sums,leaves=leaves,comp=comp,pending=pending,rows=rows,run=run)
    employees=db.query(Employee).filter_by(active=True).all()
    run=db.query(CalculationRun).filter_by(month=month).order_by(CalculationRun.id.desc()).first()
    rows=[]
    if run:
        for e in employees:
            dr=db.query(DayResult).filter_by(run_id=run.id,employee_id=e.employee_id).all()
            rows.append({"emp":e,"working":sum(x.working_day for x in dr),"holiday":sum(x.holiday_worked for x in dr),
                         "allowance":sum(x.allowance for x in dr)})
    exc=db.query(ExceptionRecord).filter_by(status="Open").count()
    pending=db.query(CompOff).filter_by(status="Pending").count()
    return page(request,db,"dashboard.html",month=month,employees=employees,rows=rows,run=run,exceptions=exc,pending=pending,
                open_exceptions=db.query(ExceptionRecord).filter_by(status="Open").order_by(ExceptionRecord.work_date.desc()).limit(30).all(),
                comp_requests=db.query(CompOff).filter_by(status="Pending").all())

def parse_date(v):
    if pd.isna(v): raise ValueError("Date is required")
    if isinstance(v,(datetime,date)): return v.date() if isinstance(v,datetime) else v
    return pd.to_datetime(str(v),dayfirst=False).date()

def read_upload(file:UploadFile):
    raw=file.file.read()
    if file.filename.lower().endswith((".xlsx",".xls")): return pd.read_excel(io.BytesIO(raw)).fillna("")
    if file.filename.lower().endswith(".csv"): return pd.read_csv(io.BytesIO(raw)).fillna("")
    raise HTTPException(400,"Upload an .xlsx or .csv file")

@app.get("/imports",response_class=HTMLResponse)
def imports_page(request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"HR/Admin")
    return page(request,db,"imports.html",message=None,error=None)

@app.post("/imports/{kind}")
async def import_data(kind:str,request:Request,file:UploadFile=File(...),db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"HR/Admin")
    df=read_upload(file)
    df.columns=[str(c).strip().lower().replace(" ","").replace("_","") for c in df.columns]
    required={"roster":["employeeid","date","shifttype"],"attendance":["employeeid","date"],
              "leave":["employeeid","leavetype","date"],"holidays":["date","holidayname"],
              "employees":["employeeid","employeename","username","role"]}.get(kind)
    if not required: raise HTTPException(404,"Unknown import type")
    if any(c not in df.columns for c in required):
        raise HTTPException(400,"Missing columns. Required: "+", ".join(required))
    count=0; errors=[]
    for idx,row in df.iterrows():
        try:
            if kind=="roster":
                eid=str(row["employeeid"]).strip(); dt=parse_date(row["date"]); shift=str(row["shifttype"]).strip().title()
                if shift not in SHIFTS: raise ValueError("ShiftType must be Night, Morning, Noon or Off")
                obj=db.query(Roster).filter_by(employee_id=eid,work_date=dt).first()
                if not db.query(Employee).filter_by(employee_id=eid).first(): raise ValueError("Unknown EmployeeID")
                if obj: obj.shift_type=shift
                else: db.add(Roster(employee_id=eid,work_date=dt,shift_type=shift))
            elif kind=="attendance":
                eid=str(row["employeeid"]).strip(); dt=parse_date(row["date"])
                obj=db.query(Attendance).filter_by(employee_id=eid,work_date=dt).first()
                vals=dict(login=str(row.get("login","")).strip() or None,logout=str(row.get("logout","")).strip() or None,
                          status=str(row.get("status","")).strip().title() or None)
                if obj:
                    for k,v in vals.items(): setattr(obj,k,v)
                else: db.add(Attendance(employee_id=eid,work_date=dt,**vals))
            elif kind=="leave":
                eid=str(row["employeeid"]).strip(); dt=parse_date(row["date"]); typ=str(row["leavetype"]).strip().upper()
                if typ not in LEAVES: raise ValueError("LeaveType must be CL, SL, EL or LOP")
                obj=db.query(LeaveRecord).filter_by(employee_id=eid,leave_date=dt).first()
                if obj: obj.leave_type=typ
                else: db.add(LeaveRecord(employee_id=eid,leave_date=dt,leave_type=typ))
            elif kind=="holidays":
                dt=parse_date(row["date"]); name=str(row["holidayname"]).strip()
                obj=db.query(Holiday).filter_by(holiday_date=dt).first()
                if obj: obj.holiday_name=name
                else: db.add(Holiday(holiday_date=dt,holiday_name=name))
            elif kind=="employees":
                eid=str(row["employeeid"]).strip(); name=str(row["employeename"]).strip(); username=str(row["username"]).strip()
                role=str(row["role"]).strip()
                if role not in ["Employee","Manager","HR/Admin"]: raise ValueError("Role must be Employee, Manager or HR/Admin")
                obj=db.query(Employee).filter_by(employee_id=eid).first()
                if obj:
                    obj.name=name; obj.username=username; obj.role=role
                else:
                    db.add(Employee(employee_id=eid,name=name,username=username,password_hash=pwd.hash("Welcome@123"),
                                    role=role,manager_username=str(row.get("managerusername","manager")).strip() or "manager"))
            count+=1
        except Exception as ex: errors.append(f"Row {idx+2}: {ex}")
    db.commit()
    return page(request,db,"imports.html",message=f"Imported/updated {count} rows from {file.filename}.",error="; ".join(errors[:8]) if errors else None)

@app.post("/calculate")
def calculate(request:Request,month:str=Form(...),db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"HR/Admin")
    try: start=date.fromisoformat(month+"-01")
    except: raise HTTPException(400,"Month must be YYYY-MM")
    end=date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
    run=CalculationRun(month=month,created_by=u.username,status="Calculated")
    db.add(run); db.flush()
    employees=db.query(Employee).filter_by(active=True).all()
    total=0
    # Rebuild open exceptions for selected month
    db.query(ExceptionRecord).filter(ExceptionRecord.work_date>=start,ExceptionRecord.work_date<=end,ExceptionRecord.status=="Open").delete(synchronize_session=False)
    for emp in employees:
        rosters={x.work_date:x for x in db.query(Roster).filter_by(employee_id=emp.employee_id).filter(Roster.work_date>=start,Roster.work_date<=end).all()}
        attends={x.work_date:x for x in db.query(Attendance).filter_by(employee_id=emp.employee_id).filter(Attendance.work_date>=start,Attendance.work_date<=end).all()}
        leaves={x.leave_date:x for x in db.query(LeaveRecord).filter_by(employee_id=emp.employee_id).filter(LeaveRecord.leave_date>=start,LeaveRecord.leave_date<=end).all()}
        holidays={x.holiday_date:x for x in db.query(Holiday).filter(Holiday.holiday_date>=start,Holiday.holiday_date<=end).all()}
        for dnum in range(1,end.day+1):
            dt=date(start.year,start.month,dnum); r=rosters.get(dt); a=attends.get(dt); lv=leaves.get(dt)
            present=False
            if a:
                status=(a.status or "").lower()
                present=status=="present" if status in ("present","absent") else bool(a.login and a.logout)
            shift=r.shift_type if r else None
            allowance=RATES.get(shift,0) if r and shift!="Off" and present else 0
            working=bool(r and shift!="Off" and present)
            holiday=bool(dt in holidays and present)
            weekly=bool(r and shift=="Off" and present)
            if r and not a and shift!="Off":
                db.add(ExceptionRecord(employee_id=emp.employee_id,work_date=dt,exception_type="Roster without attendance",detail=f"{shift} shift rostered but no attendance record"))
            if a and not r:
                db.add(ExceptionRecord(employee_id=emp.employee_id,work_date=dt,exception_type="Attendance without roster",detail="Attendance exists but no roster assignment"))
            if a and ((a.login and not a.logout) or (a.logout and not a.login)):
                db.add(ExceptionRecord(employee_id=emp.employee_id,work_date=dt,exception_type="Missing punch",detail="Login or logout punch is missing"))
            if r and a and shift!="Off" and not present:
                db.add(ExceptionRecord(employee_id=emp.employee_id,work_date=dt,exception_type="Roster mismatch",detail=f"{shift} shift rostered but attendance is absent/incomplete"))
            if lv and (r or a):
                db.add(ExceptionRecord(employee_id=emp.employee_id,work_date=dt,exception_type="Leave conflict",detail=f"{lv.leave_type} leave overlaps roster/attendance"))
            db.add(DayResult(run_id=run.id,employee_id=emp.employee_id,work_date=dt,shift_type=shift,present=present,
                             working_day=working,holiday_worked=holiday,weekly_off_worked=weekly,allowance=allowance,
                             leave_type=lv.leave_type if lv else None))
            total+=allowance
            if holiday or weekly:
                exists=db.query(CompOff).filter_by(employee_id=emp.employee_id,earned_date=dt).first()
                if not exists: db.add(CompOff(employee_id=emp.employee_id,earned_date=dt,
                                               reason="Holiday worked" if holiday else "Weekly off worked",status="Pending"))
    run.total_amount=total
    db.commit()
    return RedirectResponse(f"/dashboard?month={month}",303)

@app.post("/exceptions/{exception_id}/resolve")
def resolve_exception(exception_id:int,request:Request,resolution:str=Form(...),db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"Manager","HR/Admin")
    x=db.query(ExceptionRecord).get(exception_id)
    if not x: raise HTTPException(404,"Exception not found")
    x.status="Resolved"; x.resolution=resolution; db.commit()
    return RedirectResponse("/dashboard",303)

@app.post("/compoff/{comp_id}/{decision}")
def compoff_decision(comp_id:int,decision:str,request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"Manager","HR/Admin")
    c=db.query(CompOff).get(comp_id)
    if not c: raise HTTPException(404,"Comp-off request not found")
    if decision not in ["approve","reject"]: raise HTTPException(400,"Invalid decision")
    c.status="Approved" if decision=="approve" else "Rejected"; c.approved_by=u.username
    db.commit(); return RedirectResponse("/dashboard",303)

@app.post("/runs/{run_id}/manager-approve")
def manager_approve(run_id:int,request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"Manager","HR/Admin")
    run=db.query(CalculationRun).get(run_id)
    if not run: raise HTTPException(404,"Run not found")
    if run.status!="Calculated": raise HTTPException(400,"Run is not awaiting manager approval")
    run.status="Manager Approved"; run.manager_by=u.username; run.manager_at=datetime.utcnow(); db.commit()
    return RedirectResponse(f"/dashboard?month={run.month}",303)

@app.post("/runs/{run_id}/hr-approve")
def hr_approve(run_id:int,request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"HR/Admin")
    run=db.query(CalculationRun).get(run_id)
    if not run: raise HTTPException(404,"Run not found")
    if run.status!="Manager Approved": raise HTTPException(400,"Manager approval is required first")
    run.status="Payroll Approved"; run.hr_by=u.username; run.hr_at=datetime.utcnow(); db.commit()
    return RedirectResponse(f"/dashboard?month={run.month}",303)

@app.get("/payroll/{run_id}.xlsx")
def payroll_export(run_id:int,request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db); role_guard(u,"HR/Admin","Manager")
    run=db.query(CalculationRun).get(run_id)
    if not run: raise HTTPException(404,"Run not found")
    if run.status!="Payroll Approved": raise HTTPException(400,"Payroll export is available only after HR payroll approval")
    employees=db.query(Employee).filter_by(active=True).all(); out=[]
    for e in employees:
        rows=db.query(DayResult).filter_by(run_id=run.id,employee_id=e.employee_id).all()
        leaves={t:sum(x.leave_type==t for x in rows) for t in LEAVES}
        comp=db.query(CompOff).filter_by(employee_id=e.employee_id,status="Approved").count()
        out.append({"EmployeeID":e.employee_id,"EmployeeName":e.name,"WorkingDays":sum(x.working_day for x in rows),
                    "NightShifts":sum(x.shift_type=="Night" and x.present for x in rows),
                    "MorningShifts":sum(x.shift_type=="Morning" and x.present for x in rows),
                    "NoonShifts":sum(x.shift_type=="Noon" and x.present for x in rows),
                    "HolidayWorked":sum(x.holiday_worked for x in rows),"CL":leaves["CL"],"SL":leaves["SL"],
                    "EL":leaves["EL"],"LOP":leaves["LOP"],"ApprovedCompOffBalance":comp,
                    "ShiftAllowance":sum(x.allowance for x in rows)})
    bio=io.BytesIO()
    with pd.ExcelWriter(bio,engine="openpyxl") as writer: pd.DataFrame(out).to_excel(writer,index=False,sheet_name="Payroll")
    bio.seek(0)
    return StreamingResponse(bio,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":f'attachment; filename="SAMS_Payroll_{run.month}.xlsx"'})

@app.get("/roster",response_class=HTMLResponse)
def roster_view(request:Request,month:str=latest_month(),db:Session=Depends(get_db)):
    u=require_user(request,db)
    q=db.query(Roster).filter(Roster.work_date.like(f"{month}%")).order_by(Roster.work_date, Roster.employee_id).all()
    return page(request,db,"roster.html",month=month,rows=q)

@app.get("/leave",response_class=HTMLResponse)
def leave_view(request:Request,db:Session=Depends(get_db)):
    u=require_user(request,db)
    rows=db.query(LeaveRecord).order_by(LeaveRecord.leave_date.desc()).limit(200).all()
    return page(request,db,"leave.html",rows=rows)

@app.get("/health")
def health(): return {"status":"ok","app":"SAMS"}
