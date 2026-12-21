"""State transitions shared by UI and API. Each command is atomic."""
import sqlite3
from datetime import date

ROLES = {
    "office": "业务内勤", "lead": "审批主管", "buyer": "采购专员",
    "warehouse": "仓库验收", "quality": "质量复核", "dispatch": "履约跟单",
}
RULES = {
    "request": ("office", "提交请购"),
    "approve": ("lead", "批准请购"),
    "quote": ("buyer", "登记报价"),
    "order": ("buyer", "选供应商并下单"),
    "receive": ("warehouse", "登记到货"),
    "resolve": ("quality", "关闭异常"),
    "close": ("office", "关闭请购"),
    "sale": ("office", "新建客户订单"),
    "ship": ("warehouse", "确认仓库发货"),
    "sign": ("dispatch", "登记客户签收"),
}
LABELS = {k: v[1] for k, v in RULES.items()}
STATES = {"pending":"待审批", "approved":"已审批", "ordered":"采购执行中", "closed":"已关单"}

class RuleError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status

def val(data, key, limit=100):
    v = str(data.get(key, "")).strip()
    if not v or len(v)>limit:
        raise RuleError(f"{key}不能为空，且不得超过 {limit} 字符。", 400)
    return v

def integer(data, key, low=1, high=1_000_000_000):
    try:
        raw = val(data, key, 12)
        if not raw.isascii() or not raw.isdecimal():
            raise ValueError
        n = int(raw)
    except (ValueError, TypeError):
        raise RuleError(f"{key} 必须是整数。", 400) from None
    if not low <= n <= high:
        raise RuleError(f"{key} 超出范围。", 400)
    return n

def day(data, key):
    try:
        raw = val(data, key, 10)
        result = date.fromisoformat(raw).isoformat()
        if raw != result:
            raise ValueError
        return result
    except ValueError:
        raise RuleError(f"{key} 请填写 YYYY-MM-DD。", 400) from None

def lookup(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    if row is None:
        raise RuleError("记录不存在。", 404)
    return row

def require(req, state):
    if req["state"] != state:
        raise RuleError(f"该操作要求状态为「{STATES[state]}」，现在是「{STATES[req['state']]}」。")

def accepted(db, order_id):
    return db.execute("SELECT COALESCE(SUM(received-damaged),0) FROM receipts WHERE order_id=?",
                      (order_id,)).fetchone()[0]

def execute(store, role, action, data):
    if action not in RULES:
        raise RuleError("未知操作。", 404)
    if role != RULES[action][0]:
        raise RuleError(f"请切换到「{ROLES[RULES[action][0]]}」角色。", 403)
    try:
        with store.connect(write=True) as db:
            rid, detail = command(db, action, data)
            db.execute("INSERT INTO events(request_id,role,action,detail) VALUES (?,?,?,?)",
                       (rid, role, action, detail))
            return rid
    except sqlite3.IntegrityError:
        raise RuleError("记录重复或不符合数据约束，操作未保存。") from None

def command(db, action, d):
    if action == "request":
        item, qty, due = val(d,"item"), integer(d,"qty", high=100_000), day(d,"due")
        rid = db.execute("INSERT INTO requests(item,qty,due,state) VALUES (?,?,?,'pending')",
                         (item, qty, due)).lastrowid
        return rid, f"{item} × {qty}，需求日期 {due}"
    rid = integer(d,"request_id")
    req = lookup(db,"SELECT * FROM requests WHERE id=?",rid)
    if action == "approve":
        require(req,"pending")
        db.execute("UPDATE requests SET state='approved' WHERE id=?",(rid,))
        return rid, "主管审批通过"
    if action == "quote":
        require(req,"approved")
        supplier, cents, eta = val(d,"supplier"), integer(d,"cents"), day(d,"eta")
        db.execute("INSERT INTO quotes(request_id,supplier,cents,eta) VALUES (?,?,?,?)",
                   (rid,supplier,cents,eta))
        return rid, f"{supplier}｜单价 {cents // 100}.{cents % 100:02d} 元｜预计到货 {eta}"
    if action == "order":
        require(req,"approved")
        q = lookup(db,"SELECT * FROM quotes WHERE id=? AND request_id=?",integer(d,"quote_id"),rid)
        if q["eta"] > req["due"]:
            raise RuleError("报价交期晚于需求日期，不能选为本单供应商。")
        oid = db.execute("INSERT INTO orders(request_id,quote_id) VALUES (?,?)",(rid,q["id"])).lastrowid
        db.execute("UPDATE requests SET state='ordered' WHERE id=?",(rid,))
        return rid, f"采购单 PO-{oid:04d}｜{q['supplier']}"
    if action in {"sale","ship","sign"}:
        require(req,"closed")
        return fulfill(db,action,req,d)
    require(req,"ordered")
    order = lookup(db,"SELECT * FROM orders WHERE request_id=?",rid)
    if action == "receive":
        ref, total, broken = val(d,"ref"), integer(d,"received",high=100_000), integer(d,"damaged",0,100_000)
        if db.execute("SELECT 1 FROM receipts WHERE order_id=? AND ref=?",(order["id"],ref)).fetchone():
            raise RuleError("该到货批次已登记，未重复入账。")
        if broken > total:
            raise RuleError("破损数不能超过本批到货数。",400)
        if accepted(db,order["id"]) + total > req["qty"]:
            raise RuleError("本批实到超过剩余应补数量。")
        row = db.execute("INSERT INTO receipts(order_id,ref,received,damaged) VALUES (?,?,?,?)",
                         (order["id"],ref,total,broken)).lastrowid
        if broken:
            db.execute("INSERT INTO cases(receipt_id,note,state) VALUES (?,?,'open')",
                       (row,f"{ref} 实到 {total}，破损 {broken}，未计入合格数量。"))
        return rid, f"{ref} 实到 {total}，合格 {total-broken}，破损 {broken}"
    if action == "resolve":
        cid, resolution = integer(d,"case_id"), val(d,"resolution",300)
        case = lookup(db,"""SELECT c.* FROM cases c JOIN receipts r ON r.id=c.receipt_id
                         WHERE c.id=? AND r.order_id=?""",cid,order["id"])
        if case["state"] != "open":
            raise RuleError("该异常已经关闭。")
        if accepted(db,order["id"]) != req["qty"]:
            raise RuleError("请先补齐合格数量，再复核关闭异常。")
        db.execute("UPDATE cases SET state='closed',resolution=? WHERE id=?",(resolution,cid))
        return rid, f"异常 EX-{cid:04d} 已复核：{resolution}"
    if accepted(db,order["id"]) != req["qty"]:
        raise RuleError("合格数量尚未收齐，不能关单。")
    if db.execute("""SELECT 1 FROM cases c JOIN receipts r ON r.id=c.receipt_id
                 WHERE r.order_id=? AND c.state='open'""",(order["id"],)).fetchone():
        raise RuleError("还有未关闭的质量异常，不能关单。")
    db.execute("UPDATE requests SET state='closed' WHERE id=?",(rid,))
    return rid, "合格数量收齐，质量异常全部复核，业务关单"


def fulfill(db, action, req, d):
    rid = req["id"]
    if action == "sale":
        qty, customer = integer(d,"qty",high=100_000), val(d,"customer")
        reserved = db.execute("SELECT COALESCE(SUM(qty),0) FROM sales WHERE request_id=?",(rid,)).fetchone()[0]
        # A closed lot has exactly its requested quantity in good receipts.
        if reserved+qty > req["qty"]:
            raise RuleError("此批合格库存不足，未创建订单。")
        sid = db.execute("INSERT INTO sales(request_id,customer,qty) VALUES (?,?,?)",
                         (rid,customer,qty)).lastrowid
        return rid,f"客户单 SO-{sid:04d}｜{customer}｜预留 {qty} 件"
    sale = lookup(db,"SELECT * FROM sales WHERE id=? AND request_id=?",integer(d,"sale_id"),rid)
    if action == "ship":
        ref,qty = val(d,"ref"),integer(d,"qty",high=100_000)
        sent = db.execute("SELECT COALESCE(SUM(qty),0) FROM shipments WHERE sale_id=?",(sale["id"],)).fetchone()[0]
        if sent+qty>sale["qty"]:
            raise RuleError("发货数量超过客户订单剩余未发数量。")
        db.execute("INSERT INTO shipments(sale_id,ref,qty) VALUES (?,?,?)",(sale["id"],ref,qty))
        return rid,f"客户单 SO-{sale['id']:04d}｜已发出 {qty} 件｜批次 {ref}"
    shipment=lookup(db,"SELECT * FROM shipments WHERE id=? AND sale_id=?",
                    integer(d,"shipment_id"),sale["id"])
    if shipment["signed"]:
        raise RuleError("该批次已签收。")
    db.execute("UPDATE shipments SET signed=1 WHERE id=?",(shipment["id"],))
    return rid,f"客户单 SO-{sale['id']:04d}｜已签收 {shipment['qty']} 件｜批次 {shipment['ref']}"
