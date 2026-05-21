"""Seed HR data on first startup (if employees table is empty)."""

import logging
from datetime import date, datetime, timezone

from sqlalchemy import select, func

from app.database import async_session
from app.models.employee import Employee
from app.models.contract import Contract, Amendment
from app.models.payroll import PayrollRecord, SalaryChange
from app.models.document import EmployeeDocument

logger = logging.getLogger(__name__)


async def seed_hr_data():
    async with async_session() as db:
        count = await db.execute(select(func.count()).select_from(Employee))
        if count.scalar() > 0:
            return

        logger.info("Seeding HR demo data …")

        # ── Employees ──
        e1 = Employee(
            employee_id="e1",
            first_name="Jana", last_name="Nováková",
            birth_date=date(1990, 3, 15), birth_number="905315/1234",
            personal_id_type="OP", personal_id_number="123456789",
            nationality="CZ", gender="žena",
            email_work="jana.novakova@firma.cz", email_personal="jana.novakova@gmail.com",
            phone_work="+420 601 111 111", phone_personal="+420 701 111 111",
            addr_street="Vodičkova 12", addr_city="Praha", addr_zip="11000", addr_country="CZ",
            emergency_contact_name="Petr Novák", emergency_contact_phone="+420 602 222 222",
            hire_date=date(2023, 1, 15), status="aktivní",
            department="Vývoj", position="Senior Software Engineer",
            employment_type="HPP", work_location="hybrid", seniority_level="senior",
            bank_account="CZ6508000000192000145399", tax_residence="CZ",
            tax_discount_children=1, tax_discount_spouse=False,
            pension_pillar_3=True, pension_employer_pct=3.0,
            health_insurer_code="111", health_insurer_valid_from=date(2023, 1, 15),
        )
        e2 = Employee(
            employee_id="e2",
            first_name="Tomáš", last_name="Dvořák",
            birth_date=date(1995, 7, 22), birth_number="950722/5678",
            personal_id_type="OP", personal_id_number="987654321",
            nationality="CZ", gender="muž",
            email_work="tomas.dvorak@firma.cz",
            phone_work="+420 601 333 333",
            addr_street="Husova 5", addr_city="Brno", addr_zip="60200", addr_country="CZ",
            hire_date=date(2026, 3, 1), status="zkušební doba",
            department="Marketing", position="Marketing Specialist",
            employment_type="DPP", work_location="office", seniority_level="junior",
            bank_account="CZ6508000000192000145400", tax_residence="CZ",
            health_insurer_code="207", health_insurer_valid_from=date(2026, 3, 1),
        )
        e3 = Employee(
            employee_id="e3",
            first_name="Martin", last_name="Svoboda",
            birth_date=date(1985, 11, 3), birth_number="851103/9012",
            personal_id_type="pas", personal_id_number="CZ12345678",
            nationality="CZ", gender="muž",
            email_work="martin.svoboda@firma.cz", email_personal="martin.svoboda@email.cz",
            phone_work="+420 601 555 555", phone_personal="+420 701 555 555",
            addr_street="Masarykova 88", addr_city="Ostrava", addr_zip="70200", addr_country="CZ",
            hire_date=date(2020, 6, 1), end_date=date(2026, 2, 28), status="ukončen",
            department="Obchod", position="B2B Consultant",
            employment_type="B2B", work_location="remote", seniority_level="lead",
            bank_account="CZ6508000000192000145401", tax_residence="CZ",
            tax_discount_children=2, tax_discount_spouse=True,
            health_insurer_code="201", health_insurer_valid_from=date(2020, 6, 1),
        )
        db.add_all([e1, e2, e3])
        await db.flush()

        # ── Contracts ──
        c1 = Contract(
            contract_id="c1", employee_id="e1", contract_type="HPP",
            valid_from=date(2023, 1, 15), weekly_hours=40, notice_period_days=60,
            probation_end_date=date(2023, 4, 15), remote_allowed=True,
            signed_date=date(2023, 1, 10), gdpr_consent=True,
        )
        c2 = Contract(
            contract_id="c2", employee_id="e2", contract_type="DPP",
            valid_from=date(2026, 3, 1), valid_to=date(2026, 12, 31),
            weekly_hours=10, notice_period_days=15,
            probation_end_date=date(2026, 6, 1),
            hourly_rate=350, rate_currency="CZK",
            signed_date=date(2026, 2, 25), gdpr_consent=True,
        )
        c3 = Contract(
            contract_id="c3", employee_id="e3", contract_type="B2B",
            valid_from=date(2020, 6, 1), valid_to=date(2026, 2, 28),
            weekly_hours=40, notice_period_days=30, non_compete_months=6,
            hourly_rate=1200, monthly_rate=160000, rate_currency="CZK",
            signed_date=date(2020, 5, 20), gdpr_consent=True,
        )
        db.add_all([c1, c2, c3])
        await db.flush()

        # ── Amendment ──
        a1 = Amendment(
            amendment_id="a1", contract_id="c1",
            valid_from=date(2024, 1, 1),
            description="Zvýšení mzdy a změna pracovní doby",
        )
        db.add(a1)

        # ── Payroll ──
        db.add_all([
            PayrollRecord(
                payroll_id="p1", employee_id="e1", period_year=2026, period_month=3,
                gross_salary=75000, salary_currency="CZK", bonus=5000, bonus_type="výkonnostní",
                tax_deducted=11250, social_insurance_employee=4875, social_insurance_employer=18600,
                health_insurance_employee=3375, health_insurance_employer=6750,
                net_salary=55500, payment_date=date(2026, 4, 10),
            ),
            PayrollRecord(
                payroll_id="p2", employee_id="e1", period_year=2026, period_month=2,
                gross_salary=75000, salary_currency="CZK",
                tax_deducted=11250, social_insurance_employee=4875, social_insurance_employer=18600,
                health_insurance_employee=3375, health_insurance_employer=6750,
                net_salary=55500, payment_date=date(2026, 3, 10),
            ),
            PayrollRecord(
                payroll_id="p3", employee_id="e2", period_year=2026, period_month=3,
                gross_salary=15000, salary_currency="CZK",
                tax_deducted=2250, social_insurance_employee=975, social_insurance_employer=3720,
                health_insurance_employee=675, health_insurance_employer=1350,
                net_salary=11100, payment_date=date(2026, 4, 10),
            ),
        ])

        # ── Salary Change ──
        db.add(SalaryChange(
            change_id="sc1", employee_id="e1",
            change_date=date(2024, 1, 1), old_gross=65000, new_gross=75000,
            reason="roční navýšení", approved_by="e3",
            note="Roční hodnocení — výborné výsledky",
        ))

        # ── Documents ──
        now = datetime.now(timezone.utc)
        db.add_all([
            EmployeeDocument(document_id="d1", employee_id="e1", doc_type="smlouva", file="smlouva_novakova.pdf",
                             uploaded_at=now, signed_by_employee=True, signed_by_hr=True),
            EmployeeDocument(document_id="d2", employee_id="e1", doc_type="gdpr_souhlas", file="gdpr_novakova.pdf",
                             uploaded_at=now, signed_by_employee=True, signed_by_hr=True),
            EmployeeDocument(document_id="d3", employee_id="e1", doc_type="bozp_souhlas", file="bozp_novakova.pdf",
                             uploaded_at=now, signed_by_employee=True),
            EmployeeDocument(document_id="d4", employee_id="e1", doc_type="doklad_totoznosti", file="op_novakova.pdf",
                             uploaded_at=now, expiry_date=date(2028, 5, 20)),
            EmployeeDocument(document_id="d5", employee_id="e2", doc_type="smlouva", file="dpp_dvorak.pdf",
                             uploaded_at=now, signed_by_employee=True, signed_by_hr=True),
            EmployeeDocument(document_id="d6", employee_id="e2", doc_type="gdpr_souhlas", file="gdpr_dvorak.pdf",
                             uploaded_at=now, signed_by_employee=True, signed_by_hr=True),
        ])

        await db.commit()
        logger.info("HR seed data created (3 employees)")
