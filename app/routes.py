from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_user, login_required, logout_user, current_user
from app import app
from app.models import User
from flask import current_app
import bcrypt
from datetime import datetime
from app.services.sequence_service import generate_document_id
from functools import wraps
from flask_login import current_user
from bson.objectid import ObjectId
from flask import get_flashed_messages

def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if current_user.role != "admin":
            return "Access Denied"
        return func(*args, **kwargs)
    return wrapper


@app.route('/')
@login_required
def home():
    return redirect(url_for("dashboard"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        user_data = current_app.db.users.find_one({"username": username})

        print("User found:", user_data)
        
        if user_data:
            print("Checking password...")

        if user_data and bcrypt.checkpw(password.encode("utf-8"), user_data["password"]):
            print("Password correct")

            if not user_data.get("active", True):
                flash("Your account has been deactivated. Contact admin.")
                return redirect("/login")   

            user = User(user_data)
            login_user(user)
            current_app.db.logs.insert_one({
                "action": "LOGIN",
                "user": user_data["username"],
                "document_id": None,
                "detail": f"Login from {request.remote_addr}",
                "timestamp": datetime.utcnow()
            })
            return redirect(url_for("home"))          

        flash("Invalid credentials")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    current_app.db.logs.insert_one({
        "action": "LOGOUT",
        "user": current_user.username,
        "document_id": None,
        "detail": None,
        "timestamp": datetime.utcnow()
    })
    logout_user()
    return redirect(url_for("login"))


@app.route("/generate", methods=["POST"])
@login_required
def generate():
    org_settings = current_app.db.org_settings.find_one({"_id": "main"})
    org = org_settings["code"] if org_settings else "DRDO"

    metadata = {
        "org":            org,
        "office":         request.form.get("office", "").strip().upper(),
        "project":        request.form.get("project", "").strip().upper(),
        "doc_type":       request.form.get("doc_type", "").strip().upper(),
        "classification": request.form.get("classification", "").strip(),
        "part_control":   request.form.get("part_control", "").strip(),
        "version":        request.form.get("version", "").strip(),
    }

    title = request.form.get("title", "").strip()

    # Basic validation
    if not metadata["office"] or not metadata["project"] or not title:
        flash("Office, Project and Title are required.")
        return redirect("/new")

    # Save project to projects collection if it's new
    existing = current_app.db.projects.find_one({"code": metadata["project"]})
    if not existing:
        current_app.db.projects.insert_one({
            "code": metadata["project"],
            "created_by": current_user.username,
            "created_at": datetime.utcnow()
        })

    #metadata
    meta_values = {}
    for field in current_app.db.meta_fields.find():
        val = request.form.get(f"meta_{field['name']}", "").strip()
        if val:
            meta_values[field["name"]] = val

    # Generate ID
    document_id = generate_document_id(metadata)

    # Store document
    current_app.db.documents.insert_one({
        "document_id": document_id,
        "metadata":    metadata,
        "meta":        meta_values,
        "title":       title,
        "created_by":  current_user.username,
        "created_at":  datetime.utcnow()
    })

    # Log the action
    current_app.db.logs.insert_one({
        "action":      "Document Generated",
        "document_id": document_id,
        "user":        current_user.username,
        "timestamp":   datetime.utcnow()
    })

    return f"Generated: {document_id}"



@app.route("/new")
@login_required
def new_document():
    offices = list(current_app.db.labs.find({"active": True}))
    doc_types = list(current_app.db.doc_types.find())
    classifications = list(current_app.db.classifications.find())
    part_controls = list(current_app.db.part_controls.find())
    versions = list(current_app.db.versions.find())
    projects = list(current_app.db.projects.find())
    meta_fields    = list(current_app.db.meta_fields.find())

    return render_template(
        "new.html", 
        offices=offices,
        doc_types=doc_types,
        classifications=classifications,
        part_controls=part_controls,
        versions=versions,
        projects=projects,
        meta_fields=meta_fields
    )


@app.route("/documents")
@login_required
def list_documents():
    search = request.args.get("q", "").strip()
    f_office = request.args.get("office", "").strip()
    f_type = request.args.get("doc_type", "").strip()
    f_year = request.args.get("year", "").strip()

    query = {}

    if search:
        query["$or"] = [
            {"document_id": {"$regex": search, "$options": "i"}},
            {"title": {"$regex": search, "$options": "i"}},
            {"metadata.project": {"$regex": search, "$options": "i"}},
        ]

    if f_office:
        query["metadata.office"] = f_office

    if f_type:
        query["metadata.doc_type"] = f_type

    if f_year:
        query["document_id"] = {"$regex": f_year}

    # sort documents by newest first
    docs = list(current_app.db.documents.find(query).sort("created_at", -1))

    for doc in docs:
        doc["_id"] = str(doc["_id"])

    offices = list(current_app.db.labs.find({"active": True}))
    doc_types = list(current_app.db.doc_types.find())

    return render_template(
        "documents.html",
        documents = docs,
        search = search,
        f_office = f_office,
        f_type = f_type,
        f_year = f_year,
        offices = offices,
        doc_types = doc_types,
        total = len(docs)
    )                    


@app.route("/documents/<doc_id>")
@login_required
def document_detail(doc_id):
    # Fetch document by its MongoDB _id
    doc = current_app.db.documents.find_one({"_id": ObjectId(doc_id)})

    if not doc:
        return "Document not found", 404

    # Convert ObjectId to string for template
    doc["_id"] = str(doc["_id"])

    return render_template("document_detail.html", doc=doc)    


@app.route("/dashboard")
@login_required
def dashboard():
    from datetime import datetime
    year = str(datetime.now().year)

    # Stats cards
    total_docs    = current_app.db.documents.count_documents({})
    total_users   = current_app.db.users.count_documents({})
    total_offices = current_app.db.labs.count_documents({"active": True})

    # Count yearly docs by checking created_at datetime field
    year_start = datetime(datetime.now().year, 1, 1)
    year_end   = datetime(datetime.now().year, 12, 31, 23, 59, 59)
    yearly_docs = current_app.db.documents.count_documents({
        "created_at": {"$gte": year_start, "$lte": year_end}
    })

    # Documents per office
    office_pipeline = [
        {"$group": {"_id": "$metadata.office", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}
    ]
    office_stats = list(current_app.db.documents.aggregate(office_pipeline))

    # Documents per doc type
    type_pipeline = [
        {"$group": {"_id": "$metadata.doc_type", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}
    ]
    type_stats = list(current_app.db.documents.aggregate(type_pipeline))

    # Monthly docs — use created_at datetime range instead of $regex
    monthly_counts = [0] * 12
    for month in range(1, 13):
        from datetime import datetime
        if month == 12:
            m_start = datetime(datetime.now().year, month, 1)
            m_end   = datetime(datetime.now().year, month, 31, 23, 59, 59)
        else:
            m_start = datetime(datetime.now().year, month, 1)
            m_end   = datetime(datetime.now().year, month + 1, 1)

        count = current_app.db.documents.count_documents({
            "created_at": {"$gte": m_start, "$lt": m_end}
        })
        monthly_counts[month - 1] = count

    # Recent logs
    recent_logs = list(
        current_app.db.logs.find().sort("timestamp", -1).limit(8)
    )
    for log in recent_logs:
        log["_id"] = str(log["_id"])

    return render_template(
        "dashboard.html",
        total_docs=total_docs,
        total_users=total_users,
        total_offices=total_offices,
        yearly_docs=yearly_docs,
        office_stats=office_stats,
        type_stats=type_stats,
        monthly_counts=monthly_counts,
        recent_logs=recent_logs,
        current_year=year
    )


@app.route("/export")
@login_required
@admin_required
def export_documents():

    import pandas as pd
    from io import BytesIO
    from flask import send_file

    docs = list(current_app.db.documents.find())

    rows=[]
    for doc in docs:
        meta = doc.get("metadata", {})
        rows.append({
            "Document ID":     doc.get("document_id", ""),
            "Title":           doc.get("title", ""),
            "Org":             meta.get("org", ""),
            "Office":          meta.get("office", ""),
            "Project":         meta.get("project", ""),
            "Doc Type":        meta.get("doc_type", ""),
            "Classification":  meta.get("classification", ""),
            "Part Control":    meta.get("part_control", ""),
            "Version":         meta.get("version", ""),
            "Created By":      doc.get("created_by", ""),
            "Created At":      doc.get("created_at", ""),
        })
    
    df = pd.DataFrame(docs)

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Documents")

    buffer.seek(0)
    from datetime import datetime
    current_app.db.logs.insert_one({
        "action": "EXPORT",
        "user": current_user.username,
        "document_id": None,
        "detail": f"Exported {len(rows)} documents",
        "timestamp": datetime.utcnow()
    })

    # Send file to browser
    return send_file(
        buffer,
        as_attachment=True,
        download_name="docseq_export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )    

@app.route("/admin")
@login_required
@admin_required
def admin():
    org = current_app.db.org_settings.find_one({"_id": "main"})
    offices = list(current_app.db.labs.find())
    doc_types = list(current_app.db.doc_types.find())
    classes = list(current_app.db.classifications.find())
    parts = list(current_app.db.part_controls.find())
    versions = list(current_app.db.versions.find())
    users = list(current_app.db.users.find())
    meta_fields = list(current_app.db.meta_fields.find())

    for user in users:
        user["_id"] = str(user["_id"])
        user.pop("password", None)

    return render_template(
        "admin.html",
        org = org,
        offices = offices,
        doc_types = doc_types,
        classes = classes,
        parts = parts,
        versions = versions,
        users = users,
        meta_fields=meta_fields
    )     


# ----------admin action routes----------
# org settings 
@app.route("/admin/org/update", methods=["POST"])
@login_required
@admin_required
def admin_update_org():
    code = request.form.get("code", "").strip().upper()
    name = request.form.get("name", "").strip()
    if code and name:
        current_app.db.org_settings.update_one(
            {"_id": "main"},
            {"$set": {"code": code, "name":name}},
            upsert=True
        )
        flash("Org settings updated.")
    else:
        flash("Code and Name are required.")
    return redirect("/admin")

# office settings
@app.route("/admin/offices/add", methods=["POST"])
@login_required
@admin_required
def admin_offices_add():
    code = request.form.get("code", "").strip().upper()
    name = request.form.get("name", "").strip()
    if code and name:
        existing = current_app.db.labs.find_one({"code": code})
        if existing:
            flash(f"office {code} already exists.")
        else:
            current_app.db.labs.insert_one({"code": code, "name": name, "active": True})
            flash(f"öffice {code} added.")
            current_app.db.logs.insert_one({
                "action": "ADMIN",
                "user": current_user.username,
                "document_id": None,
                "detail": f"Added office {code}",
                "timestamp": datetime.utcnow()
            })
    else:
        flash("code and name are required.")
    return redirect("/admin")

@app.route("/admin/offices/remove/<code>", methods=["POST"])
@login_required
@admin_required
def admin_offices_remove(code):
    current_app.db.labs.delete_one({"code": code})
    flash(f"office {code} removed.")
    current_app.db.logs.insert_one({
        "action": "ADMIN",
        "user": current_user.username,
        "document_id": None,
        "detail": f"Removed office {code}",
        "timestamp": datetime.utcnow()
    })
    return redirect("/admin")

# DOC Types
@app.route("/admin/doctypes/add", methods=["POST"])
@login_required
@admin_required
def admin_doctypes_add():
    code = request.form.get("code", "").strip().upper()
    desc = request.form.get("desc", "").strip()
    if code and desc:
        existing = current_app.db.doc_types.find_one({"code": code})
        if existing:
            flash(f"Doc type {code} already exists.")
        else:
            current_app.db.doc_types.insert_one({"code": code, "desc": desc})
            flash(f"Doc type {code} added.")
            current_app.db.logs.insert_one({
                "action": "ADMIN",
                "user": current_user.username,
                "document_id": None,
                "detail": f"Added doc type {code}",
                "timestamp": datetime.utcnow()
            })
    else:
        flash("code and description are required.")
    return redirect("/admin")

@app.route("/admin/doctypes/remove/<code>", methods=["POST"])
@login_required
@admin_required
def admin_doctypes_remove(code):
    current_app.db.doc_types.delete_one({"code": code})
    flash(f"Doc type {code} removed.")
    current_app.db.logs.insert_one({
        "action": "ADMIN",
        "user": current_user.username,
        "document_id": None,
        "detail": f"Removed doc type {code}",
        "timestamp": datetime.utcnow()
    })
    return redirect("/admin")

# Classification
@app.route("/admin/classifications/add", methods=["POST"])
@login_required
@admin_required
def admin_classifications_add():
    code       = request.form.get("code", "").strip()
    definition = request.form.get("definition", "").strip()
    if code and definition:
        existing = current_app.db.classifications.find_one({"code": code})
        if existing:
            flash(f"Classification {code} already exists.")
        else:
            current_app.db.classifications.insert_one({"code": code, "definition": definition})
            flash(f"Classification {code} added.")
            current_app.db.logs.insert_one({
                "action": "ADMIN",
                "user": current_user.username,
                "document_id": None,
               "detail": f"Added classification {code}",
                "timestamp": datetime.utcnow()
            })
    else:
        flash("Code and Definition are required.")
    return redirect("/admin")

@app.route("/admin/classifications/remove/<code>", methods=["POST"])
@login_required
@admin_required
def admin_classifications_remove(code):
    current_app.db.classifications.delete_one({"code": code})
    flash(f"Classification {code} removed.")
    return redirect("/admin")

# Part Controls
@app.route("/admin/parts/add", methods=["POST"])
@login_required
@admin_required
def admin_parts_add():
    code = request.form.get("code", "").strip().upper()
    desc = request.form.get("desc", "").strip()
    if code and desc:
        existing = current_app.db.part_controls.find_one({"code": code})
        if existing:
            flash(f"Part control {code} already exists.")
        else:
            current_app.db.part_controls.insert_one({"code": code, "desc": desc})
            flash(f"Part control {code} added.")
            current_app.db.logs.insert_one({
                "action": "ADMIN",
                "user": current_user.username,
                "document_id": None,
                "detail": f"Added part control {code}",
                "timestamp": datetime.utcnow()
            })
    else:
        flash("Code and Description are required.")
    return redirect("/admin")

@app.route("/admin/parts/remove/<code>", methods=["POST"])
@login_required
@admin_required
def admin_parts_remove(code):
    current_app.db.part_controls.delete_one({"code": code})
    flash(f"Part control {code} removed.")
    return redirect("/admin")
                    
# versions
@app.route("/admin/versions/add", methods=["POST"])
@login_required
@admin_required
def admin_versions_add():
    code = request.form.get("code", "").strip()
    desc = request.form.get("desc", "").strip()
    if code and desc:
        existing = current_app.db.versions.find_one({"code": code})
        if existing:
            flash(f"Version {code} already exists.")
        else:
            current_app.db.versions.insert_one({"code": code, "desc": desc})
            flash(f"Version {code} added.")
            current_app.db.logs.insert_one({
                "action": "ADMIN",
                "user": current_user.username,
                "document_id": None,
                "detail": f"Added version {code}",
                "timestamp": datetime.utcnow()
            })
    else:
        flash("Code and Description are required.")
    return redirect("/admin")

@app.route("/admin/versions/remove/<code>", methods=["POST"])
@login_required
@admin_required
def admin_versions_remove(code):
    current_app.db.versions.delete_one({"code": code})
    flash(f"Version {code} removed.")
    return redirect("/admin")

#users
@app.route("/admin/users/add", methods=["POST"])
@login_required
@admin_required
def admin_users_add():
    import bcrypt
    username = request.form.get("username", "").strip().lower()
    password = request.form.get("password", "").strip()
    role     = request.form.get("role", "user").strip()
    org      = request.form.get("org", "").strip().upper()
    if not username or not password:
        flash("Username and password are required.")
        return redirect("/admin")
    existing = current_app.db.users.find_one({"username": username})
    if existing:
        flash(f"User '{username}' already exists.")
        return redirect("/admin")
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    current_app.db.users.insert_one({
        "username": username,
        "password": hashed,
        "role":     role,
        "org":      org,
        "active":   True
    })
    flash(f"User '{username}' created.")
    current_app.db.logs.insert_one({
        "action": "ADMIN",
        "user": current_user.username,
        "document_id": None,
        "detail": f"Created user {username}",
        "timestamp": datetime.utcnow()
    })
    return redirect("/admin")

@app.route("/admin/users/toggle/<user_id>", methods=["POST"])
@login_required
@admin_required
def admin_users_toggle(user_id):
    from bson.objectid import ObjectId
    user = current_app.db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        flash("User not found.")
        return redirect("/admin")
    # Prevent admin from deactivating themselves
    if user["username"] == current_user.username:
        flash("You cannot deactivate your own account.")
        return redirect("/admin")
    new_status = not user.get("active", True)
    current_app.db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"active": new_status}}
    )
    status_word = "activated" if new_status else "deactivated"
    flash(f"User '{user['username']}' {status_word}.")
    current_app.db.logs.insert_one({
        "action": "ADMIN",
        "user": current_user.username,
        "document_id": None,
        "detail": f"User {user['username']} {status_word}",
        "timestamp": datetime.utcnow()
    })
    return redirect("/admin")
# ----------------------------------------------------------------

# admin/metafields
@app.route("/admin/metafields/add", methods=["POST"])
@login_required
@admin_required
def admin_metafields_add():
    name = request.form.get("name", "").strip().upper()
    field_type = request.form.get("field_type", "text").strip()
    required = request.form.get("required", "false") == "true"
    if not name:
        flash("Name is required.")
        return redirect("/admin?tab=metafields")
    existing = current_app.db.meta_fields.find_one({"name": name})
    if existing:
        flash(f"Field '{name}' already exists.")
        return redirect("/admin?tab=metafields")
    current_app.db.meta_fields.insert_one({
        "name":       name,
        "field_type": field_type,
        "required":   required
    })    
    flash(f"Field '{name}' added.")
    current_app.db.logs.insert_one({
        "action": "ADMIN",
        "user": current_user.username,
        "document_id": None,
        "detail": f"Added meta field: {name}",
        "timestamp": datetime.utcnow()
    })
    return redirect("/admin?tab=metafields")

@app.route("/admin/metafields/remove/<name>", methods=["POST"])
@login_required
@admin_required
def admin_metafields_remove(name):
    current_app.db.meta_fields.delete_one({"name": name})
    flash(f"Field '{name}' removed.")
    return redirect("/admin?tab=metafields")


#logs
@app.route("/logs")
@login_required
@admin_required
def audit_logs():
    # Filters
    f_action = request.args.get("action", "").strip()
    f_user   = request.args.get("user", "").strip()

    query = {}
    if f_action:
        query["action"] = f_action
    if f_user:
        query["user"] = {"$regex": f_user, "$options": "i"}

    # Pagination
    page     = int(request.args.get("page", 1))
    per_page = 50
    skip     = (page - 1) * per_page

    total = current_app.db.logs.count_documents(query)
    logs  = list(
        current_app.db.logs.find(query)
        .sort("timestamp", -1)
        .skip(skip)
        .limit(per_page)
    )

    for log in logs:
        log["_id"] = str(log["_id"])

    total_pages = (total + per_page - 1) // per_page

    return render_template("logs.html",
        logs=logs,
        f_action=f_action,
        f_user=f_user,
        page=page,
        total=total,
        total_pages=total_pages
    )