import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import { phase3 } from "./phase3";
import { phase45 } from "./phase45";
import { phase678 } from "./phase678";

export type Lang = "fa" | "en";

const resources = {
  en: { translation: {
    appName: "ProjectFlow PMIS",
    login: { title: "Sign in", username: "Username", password: "Password", submit: "Sign in", failed: "Invalid username or password." },
    nav: { dashboard: "Dashboard", mdr: "MDR", projects: "Projects", companies: "Companies", audit: "Audit log" },
    common: { save: "Save", saved: "Saved.", error: "Something went wrong.", empty: "No data", active: "Active", yes: "Yes", no: "No", edit: "Edit", view: "View", delete: "Delete", search: "Search", notFound: "Not found or no access." },
    project: { select: "Select project", new: "New project", code: "Project code", name: "Name", description: "Description", status: "Status", start: "Start", end: "End", timezone: "Time zone", client: "Client company",
      initialAdminHint: "Optionally assign the first Project Administrator (system administrators see all projects anyway).", initialAdminUser: "Initial administrator", initialAdminCompany: "Administrator's company",
      addCompany: "Add company", addMember: "Add member", statuses: { active: "Active", on_hold: "On hold", completed: "Completed", archived: "Archived" },
      tabs: { overview: "Overview", companies: "Companies", members: "Members", roles: "Roles" } },
    company: { new: "New company", code: "Code", name: "Name", legalName: "Legal name", type: "Type", phone: "Phone", projectRole: "Project role",
      types: { owner: "Owner", pmc: "PMC", consultant: "Consultant", epc_contractor: "EPC Contractor", subcontractor: "Subcontractor", supplier: "Supplier", vendor: "Vendor", other: "Other" } },
    member: { user: "User", role: "Role", remove: "Remove", removeConfirm: "Remove this member from the project?" },
    role: { new: "New role", edit: "Edit role", name: "Name", code: "Code", type: "Type", system: "System", custom: "Custom", permissions: "Permissions", copyFrom: "Copy permissions from", deleteConfirm: "Delete this role?" },
    audit: { time: "Time", actor: "User", action: "Action", entity: "Entity" },
    mdr: { title: "Master Document Register", newDoc: "New document", importMdr: "Import", exportCsv: "Export CSV", exportXlsx: "Export Excel", columns: "Columns", views: "Saved views", saveView: "Save view",
      viewName: "View name", search: "Search number or title", overdue: "Overdue only", incomplete: "Incomplete", incompleteOnly: "Incomplete only", clear: "Clear filters", total: "documents", autoNumber: "Auto (by numbering rule)",
      template: "Download template", noEngConfig: "This project has no engineering configuration yet.", seed: "Create standard configuration",
      cols: { document_number: "Document No.", title: "Title", discipline: "Discipline", document_type: "Type", package: "Package", originator: "Originator", responsible: "Responsible",
        revision: "Rev.", status: "Status", planned: "Planned", forecast: "Forecast", actual: "Actual", priority: "Priority", weight: "Weight", progress: "Progress", overdue: "Overdue", updated: "Updated" },
      priorities: { low: "Low", normal: "Normal", high: "High", critical: "Critical" }, lifecycles: { active: "Active", on_hold: "On hold", cancelled: "Cancelled", archived: "Archived" } },
    doc: { back: "Back to MDR", overview: "Overview", revisions: "Revisions", files: "Files", history: "History", newRevision: "New revision", revisionCode: "Revision code (optional)",
      changeSummary: "Change summary", submit: "Submit", close: "Close revision", closeConfirm: "Close this revision? A closed revision can no longer be changed.", changeStatus: "Change status",
      reason: "Reason", upload: "Upload file", download: "Download", deleteFile: "Delete", deleteConfirm: "Delete this file?", noFiles: "No files", closed: "Closed", submitted: "Submitted", open: "Open",
      revisionFor: "Revision", lifecycle: "Lifecycle", futurePhases: "Workflow tasks, related TQs and materials appear here in later phases." },
    imp: { title: "Import MDR", step1: "Upload", step2: "Map columns", step3: "Validate", step4: "Done", mode: "Mode", modes: { create: "Create new", update: "Update existing", upsert: "Create or update" },
      mapHint: "Match each field to a column of your file. Fields marked * are required.", rows: "rows", willCreate: "to create", willUpdate: "to update", errorsFound: "errors found",
      downloadErrors: "Download errors", validate: "Validate", execute: "Run import", done: "Import finished", failed: "Import failed", noColumn: "— not imported —", datesHint: "Dates may be Gregorian (YYYY-MM-DD) or Jalali (1405/01/15).",
      queued: "The import is running in the background; refresh to see the result.",
      codesMissing: "{{count}} codes in the file are not defined in this project yet.", codesWillBeCreated: "These {{count}} codes will be created when you run the import (name = code; edit them later in the project settings).",
      disciplines: "Disciplines", documentTypes: "Document types", createCodes: "Create these {{count}} codes and validate again", dontCreateCodes: "Don't create them",
      codesNeedAdmin: "Ask a project administrator to define these codes, or to run this import.", codesCreated: "new disciplines: {{disc}}, new document types: {{types}}" },
    eng: { title: "Engineering settings", disciplines: "Disciplines", types: "Document types", statuses: "Statuses", packages: "Packages", numbering: "Numbering", settings: "Rules",
      add: "Add", preview: "Preview next number", scope: "Counter scope", padding: "Digits", reset: "Reset", pattern: "Pattern", rulesActive: "Active", defaultWeight: "Default weight",
      color: "Color", category: "Category", terminal: "Terminal", progressPct: "Progress %", allowedNext: "Allowed next statuses", requiredMeta: "Required metadata", fileTypes: "Allowed file types",
      numberingScope: "Document numbers unique per", allowManual: "Allow manual numbers", initialStatus: "Initial status", requireAttachment: "Require a file before submit", codeScheme: "Revision code scheme",
      firstCode: "First code", requirePrevClosed: "Previous revision must be closed", maxSize: "Max file size (MB)", extensions: "Allowed extensions", sortOrder: "Order" },
    header: { logout: "Sign out", language: "Language", theme: "Dark mode", calendar: "Calendar" },
    calendar: { jalali: "Jalali", gregorian: "Gregorian" },
    dashboard: { welcome: "Welcome", placeholder: "Dashboard modules will appear here in later phases." },
    errors: { required: "This field is required." },
  } },
  fa: { translation: {
    appName: "پروجکت‌فلو PMIS",
    login: { title: "ورود", username: "نام کاربری", password: "گذرواژه", submit: "ورود", failed: "نام کاربری یا گذرواژه نادرست است." },
    nav: { dashboard: "داشبورد", mdr: "MDR", projects: "پروژه‌ها", companies: "شرکت‌ها", audit: "گزارش ممیزی" },
    common: { save: "ذخیره", saved: "ذخیره شد.", error: "خطایی رخ داد.", empty: "داده‌ای نیست", active: "فعال", yes: "بله", no: "خیر", edit: "ویرایش", view: "مشاهده", delete: "حذف", search: "جستجو", notFound: "پیدا نشد یا دسترسی ندارید." },
    project: { select: "انتخاب پروژه", new: "پروژه جدید", code: "کد پروژه", name: "نام", description: "توضیحات", status: "وضعیت", start: "شروع", end: "پایان", timezone: "منطقه زمانی", client: "شرکت کارفرما",
      initialAdminHint: "در صورت نیاز، اولین مدیر پروژه را تعیین کنید (مدیران سیستم به هر حال همه پروژه‌ها را می‌بینند).", initialAdminUser: "مدیر اولیه", initialAdminCompany: "شرکت مدیر",
      addCompany: "افزودن شرکت", addMember: "افزودن عضو", statuses: { active: "فعال", on_hold: "متوقف", completed: "تکمیل‌شده", archived: "بایگانی" },
      tabs: { overview: "مشخصات", companies: "شرکت‌ها", members: "اعضا", roles: "نقش‌ها" } },
    company: { new: "شرکت جدید", code: "کد", name: "نام", legalName: "نام حقوقی", type: "نوع", phone: "تلفن", projectRole: "نقش در پروژه",
      types: { owner: "کارفرما", pmc: "مدیریت پروژه (PMC)", consultant: "مشاور", epc_contractor: "پیمانکار EPC", subcontractor: "پیمانکار جزء", supplier: "تأمین‌کننده", vendor: "فروشنده (Vendor)", other: "سایر" } },
    member: { user: "کاربر", role: "نقش", remove: "حذف", removeConfirm: "این عضو از پروژه حذف شود؟" },
    role: { new: "نقش جدید", edit: "ویرایش نقش", name: "نام", code: "کد", type: "نوع", system: "سیستمی", custom: "سفارشی", permissions: "دسترسی‌ها", copyFrom: "کپی دسترسی‌ها از", deleteConfirm: "این نقش حذف شود؟" },
    audit: { time: "زمان", actor: "کاربر", action: "عملیات", entity: "موجودیت" },
    mdr: { title: "فهرست مدارک اصلی (MDR)", newDoc: "مدرک جدید", importMdr: "درون‌ریزی", exportCsv: "خروجی CSV", exportXlsx: "خروجی Excel", columns: "ستون‌ها", views: "نماهای ذخیره‌شده", saveView: "ذخیره نما",
      viewName: "نام نما", search: "جستجوی شماره یا عنوان", overdue: "فقط عقب‌افتاده", incomplete: "ناقص", incompleteOnly: "فقط ناقص", clear: "پاک‌کردن فیلترها", total: "مدرک", autoNumber: "خودکار (بر اساس قاعده شماره‌گذاری)",
      template: "دریافت قالب", noEngConfig: "این پروژه هنوز تنظیمات مهندسی ندارد.", seed: "ایجاد تنظیمات استاندارد",
      cols: { document_number: "شماره مدرک", title: "عنوان", discipline: "دیسیپلین", document_type: "نوع", package: "پکیج", originator: "تهیه‌کننده", responsible: "مسئول",
        revision: "ویرایش", status: "وضعیت", planned: "برنامه", forecast: "پیش‌بینی", actual: "واقعی", priority: "اولویت", weight: "وزن", progress: "پیشرفت", overdue: "عقب‌افتاده", updated: "به‌روزرسانی" },
      priorities: { low: "کم", normal: "عادی", high: "زیاد", critical: "بحرانی" }, lifecycles: { active: "فعال", on_hold: "متوقف", cancelled: "لغو‌شده", archived: "بایگانی" } },
    doc: { back: "بازگشت به MDR", overview: "مشخصات", revisions: "ویرایش‌ها", files: "فایل‌ها", history: "تاریخچه", newRevision: "ویرایش جدید", revisionCode: "کد ویرایش (اختیاری)",
      changeSummary: "خلاصه تغییرات", submit: "ارسال", close: "بستن ویرایش", closeConfirm: "این ویرایش بسته شود؟ ویرایش بسته‌شده دیگر قابل تغییر نیست.", changeStatus: "تغییر وضعیت",
      reason: "دلیل", upload: "آپلود فایل", download: "دانلود", deleteFile: "حذف", deleteConfirm: "این فایل حذف شود؟", noFiles: "فایلی وجود ندارد", closed: "بسته", submitted: "ارسال‌شده", open: "باز",
      revisionFor: "ویرایش", lifecycle: "چرخه عمر", futurePhases: "وظایف گردش کار، TQها و اقلام مرتبط در فازهای بعدی اینجا اضافه می‌شوند." },
    imp: { title: "درون‌ریزی MDR", step1: "آپلود", step2: "نگاشت ستون‌ها", step3: "اعتبارسنجی", step4: "پایان", mode: "حالت", modes: { create: "ایجاد جدید", update: "به‌روزرسانی موجود", upsert: "ایجاد یا به‌روزرسانی" },
      mapHint: "هر فیلد را به یک ستون فایل خود وصل کنید. فیلدهای ستاره‌دار الزامی‌اند.", rows: "ردیف", willCreate: "برای ایجاد", willUpdate: "برای به‌روزرسانی", errorsFound: "خطا پیدا شد",
      downloadErrors: "دانلود خطاها", validate: "اعتبارسنجی", execute: "اجرای درون‌ریزی", done: "درون‌ریزی انجام شد", failed: "درون‌ریزی ناموفق بود", noColumn: "— وارد نشود —", datesHint: "تاریخ می‌تواند میلادی (YYYY-MM-DD) یا شمسی (1405/01/15) باشد.",
      queued: "درون‌ریزی در پس‌زمینه در حال اجراست؛ بعداً صفحه را تازه کنید.",
      codesMissing: "{{count}} کد در فایل هنوز در این پروژه تعریف نشده است.", codesWillBeCreated: "این {{count}} کد هنگام اجرای درون‌ریزی ساخته می‌شوند (نام = کد؛ بعداً در تنظیمات پروژه قابل ویرایش است).",
      disciplines: "دیسیپلین‌ها", documentTypes: "انواع مدرک", createCodes: "ساخت این {{count}} کد و اعتبارسنجی دوباره", dontCreateCodes: "ساخته نشوند",
      codesNeedAdmin: "از مدیر پروژه بخواهید این کدها را تعریف کند یا درون‌ریزی را خودش انجام دهد.", codesCreated: "دیسیپلین جدید: {{disc}}، نوع مدرک جدید: {{types}}" },
    eng: { title: "تنظیمات مهندسی", disciplines: "دیسیپلین‌ها", types: "انواع مدرک", statuses: "وضعیت‌ها", packages: "پکیج‌ها", numbering: "شماره‌گذاری", settings: "قواعد",
      add: "افزودن", preview: "پیش‌نمایش شماره بعدی", scope: "دامنه شمارنده", padding: "تعداد ارقام", reset: "بازنشانی", pattern: "الگو", rulesActive: "فعال", defaultWeight: "وزن پیش‌فرض",
      color: "رنگ", category: "دسته", terminal: "پایانی", progressPct: "درصد پیشرفت", allowedNext: "وضعیت‌های بعدی مجاز", requiredMeta: "متادیتای الزامی", fileTypes: "انواع فایل مجاز",
      numberingScope: "یکتایی شماره مدرک در سطح", allowManual: "اجازه شماره دستی", initialStatus: "وضعیت اولیه", requireAttachment: "الزام فایل قبل از ارسال", codeScheme: "روش کد ویرایش",
      firstCode: "اولین کد", requirePrevClosed: "ویرایش قبلی باید بسته باشد", maxSize: "حداکثر حجم فایل (MB)", extensions: "پسوندهای مجاز", sortOrder: "ترتیب" },
    header: { logout: "خروج", language: "زبان", theme: "حالت تیره", calendar: "تقویم" },
    calendar: { jalali: "شمسی", gregorian: "میلادی" },
    dashboard: { welcome: "خوش آمدید", placeholder: "ماژول‌های داشبورد در فازهای بعدی اضافه می‌شوند." },
    errors: { required: "این فیلد الزامی است." },
  } },
};

Object.assign(resources.en.translation, phase3.en);
Object.assign(resources.fa.translation, phase3.fa);
Object.assign(resources.en.translation, phase45.en);
Object.assign(resources.fa.translation, phase45.fa);
Object.assign(resources.en.translation, phase678.en);
Object.assign(resources.fa.translation, phase678.fa);

void i18n.use(initReactI18next).init({
  resources, lng: "fa", fallbackLng: "en", interpolation: { escapeValue: false },
});

export default i18n;
