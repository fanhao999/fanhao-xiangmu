"""Server-rendered workspaces. Business validation stays in workflow.py."""
from datetime import date, timedelta
from html import escape
from urllib.parse import urlencode
from workflow import ROLES, STATES, LABELS

def e(value):
    return escape(str(value), quote=True)

def link(role, page="all", rid=None):
    params = {"role":role,"page":page}
    if rid is not None:
        params["id"] = rid
    return "/?" + urlencode(params)

def field(name, caption, kind="text", default="", minimum=0):
    bounds = f' min="{minimum}" step="1"' if kind == "number" else ""
    return (f'<label>{caption}<input name="{name}" type="{kind}" '
            f'value="{e(default)}" maxlength="300"{bounds} required></label>')

def form(role, token, action, inputs="", **hidden):
    hidden = dict(role=role, token=token, action=action, **hidden)
    payload = "".join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k,v in hidden.items())
    title = LABELS[action] if action in LABELS else "载入分批验收案例"
    return f'<form method="post" action="/actions">{payload}<div class="fields">{inputs}</div><button>{title}</button></form>'

def matrix(headers, rows, empty):
    if not rows:
        return f'<p class="empty">{empty}</p>'
    return ('<div class="scroll"><table><thead><tr>' +
            "".join(f"<th>{x}</th>" for x in headers) + '</tr></thead><tbody>' +
            "".join("<tr>"+"".join(f"<td>{cell}</td>" for cell in row)+"</tr>" for row in rows)
            + '</tbody></table></div>')

def panel(title, body, subtitle=""):
    caption = f'<p class="muted">{subtitle}</p>' if subtitle else ''
    return f'<section class="panel"><h2>{title}</h2>{caption}{body}</section>'

def index(s, role, page, rid, token, notice=""):
    order_for = {x["request_id"]:x for x in s["orders"]}
    quote_for = {q["id"]:q for q in s["quotes"]}
    receipt_for = {r["id"]:r for r in s["receipts"]}
    req_for = {r["id"]:r for r in s["requests"]}
    order_by_id = {x["id"]:x for x in s["orders"]}
    open_count = sum(x["state"]=="open" for x in s["cases"])
    pending = sum(x["state"]=="pending" for x in s["requests"])
    active = sum(x["state"]=="ordered" for x in s["requests"])
    closed = sum(x["state"]=="closed" for x in s["requests"])
    menu = "".join(f'<a class="{"on" if p==page else ""}" href="{e(link(role,p))}">{label}</a>'
                   for p,label in (("all","采购工作台"),("orders","库存与履约"),("quality","异常中心"),("audit","操作流水")))
    roles = "".join(f'<a class="{"on" if k==role else ""}" href="{e(link(k,page,rid))}">{n}</a>'
                    for k,n in ROLES.items())
    today = date.today()
    suggested_due = (today+timedelta(days=14)).isoformat()
    message = f'<p class="notice" role="status">{e(notice)}</p>' if notice else ''
    detail = req_for.get(rid)
    if page == "audit":
        content = panel("操作流水", '<a class="quiet" href="/audit.csv">下载流水 CSV</a>' + matrix(
            ["请购单","角色","动作","说明","时间 (UTC)"], [
            (f'<a href="{e(link(role,rid=x["request_id"]))}">RQ-{x["request_id"]:04d}</a>',
            ROLES[x["role"]], LABELS[x["action"]],e(x["detail"]),e(x["at"])) for x in s["events"]],
            "还没有操作记录。"))
    elif page == "orders":
        content = fulfillment_view(s, role, token)
    elif page == "quality":
        rows=[]
        for x in s["cases"]:
            parent = order_by_id[receipt_for[x["receipt_id"]]["order_id"]]["request_id"]
            rows.append((f'EX-{x["id"]:04d}',f'<a href="{e(link(role,rid=parent))}">RQ-{parent:04d}</a>',
                         e(x["note"]), "待复核" if x["state"]=="open" else "已关闭",e(x["resolution"] or "待填写")))
        content = panel("质量异常中心",matrix(["工单","关联请购","问题","状态","处理结论"],rows,"没有异常工单。"),
                        "登记破损后自动生成工单，补齐合格件才能复核。")
    elif detail:
        content = '<a class="quiet" href="/?'+e(urlencode({"role":role}))+'">← 所有请购单</a>'
        content += detail_view(s, detail, role, token, order_for.get(rid), quote_for, suggested_due)
    else:
        metrics = "".join(f'<article><span>{label}</span><strong>{value}</strong></article>'
                          for label,value in (("待审批",pending),("采购执行中",active),("待复核异常",open_count),("已关单",closed)))
        rows = []
        for r in s["requests"]:
            po = order_for.get(r["id"])
            good = sum(x["received"]-x["damaged"] for x in s["receipts"]
                       if po and x["order_id"]==po["id"])
            rows.append((f'<a href="{e(link(role,rid=r["id"]))}">RQ-{r["id"]:04d}</a>',e(r["item"]),
                         e(r["due"]),f"{good} / {r['qty']}",f'<span class="badge">{STATES[r["state"]]}</span>'))
        content = '<div class="metrics">'+ metrics + '</div>' + panel("请购单列表",
            matrix(["单号","物料","需求日期","合格 / 需求","状态"],rows,"还没有请购单，请新建或载入案例。"))
        if role == "office":
            content += panel("新建请购",
                             form(role,token,"request", field("item","物料名称")+
                                  field("qty","需求数量","number",100,1)+field("due","需求日期","date",suggested_due)))
            if not s["requests"]:
                content += panel("先跑一遍演示",form(role,token,"demo"),
                                 "载入 100 件包装箱、两份供应商报价和待验收采购单。")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>联仓 · 协同工作台</title>
<link rel="stylesheet" href="/style.css"><body><header><div class="head">
<div class="brand">联仓<span>供应链协同</span></div><nav>{menu}</nav><span class="env">本地演示</span></div></header>
<main><div class="intro"><p class="eyebrow">SUPPLY OPERATIONS / 01</p><h1>供应链协同平台</h1>
<p>从采购验收到库存分配、发货和客户签收。</p></div><div class="role"><strong>演示身份</strong>{roles}</div>
{message}{content}<footer>联仓 · 作品集演示版 · 仅使用虚构数据</footer></main></body></html>"""

def detail_view(s, req, role, token, order, quote_for, suggested_due):
    rid = req["id"]
    state = req["state"]
    quotes = [q for q in s["quotes"] if q["request_id"]==rid]
    quotes.sort(key=lambda q:(q["eta"]>req["due"],q["cents"],q["eta"],q["id"]))
    receipts = [r for r in s["receipts"] if order and r["order_id"]==order["id"]]
    good = sum(r["received"]-r["damaged"] for r in receipts)
    ids = {r["id"] for r in receipts}
    cases = [x for x in s["cases"] if x["receipt_id"] in ids]
    make = lambda action, inputs="", **kwargs: form(role, token, action, inputs, request_id=rid, **kwargs)
    step = {"pending":"审批主管审批","approved":"采购专员登记报价并下单",
            "ordered":"仓库验收、质量复核，再由内勤关单","closed":"流程已完成"}[state]
    title = f'RQ-{rid:04d} · {e(req["item"])} <span class="badge">{STATES[state]}</span>'
    po = f'<p>采购单 PO-{order["id"]:04d} · {e(quote_for[order["quote_id"]]["supplier"])}</p>' if order else ""
    actions = make("approve") if state=="pending" and role=="lead" else ""
    if state=="ordered" and role=="office":
        actions = make("close")
    body = (f'<p>需求 {req["qty"]} 件 · 合格 {good} 件 · 待补 {req["qty"]-good} 件 · 截止 {e(req["due"])}</p>'
            f'{po}<p class="muted">下一步：{step}</p>{actions}')
    content = panel(title,body)
    if state!="pending":
        quote_rows=[]
        for q in quotes:
            ok=q["eta"]<=req["due"]
            total=q["cents"]*req["qty"]
            if state=="approved" and role=="buyer" and ok:
                choose=make("order",quote_id=q["id"])
            elif order and q["id"]==order["quote_id"]:
                choose="已选中"
            else:
                choose="符合交期" if ok else "交期不符"
            quote_rows.append((e(q["supplier"]),f'¥{total//100:,}.{total%100:02d}',e(q["eta"]),choose))
        quote_ui=matrix(["供应商","本单总价","预计到货","选择"],quote_rows,"暂无报价。")
        if state=="approved" and role=="buyer":
            quote_ui+=make("quote",field("supplier","供应商名称")+field("cents","单价（分）","number",350,1)+
                           field("eta","预计到货","date",suggested_due))
        content+=panel("供应商比价",quote_ui,"先按交期筛选，再比较合格报价的总价。")
    if order:
        receipt_ui=matrix(["到货批次","实到","合格","破损"],
                     [(e(x["ref"]),x["received"],x["received"]-x["damaged"],x["damaged"]) for x in receipts],
                     "暂无到货记录。")
        if role=="warehouse" and state=="ordered":
            receipt_ui+=make("receive",field("ref","到货批次")+field("received","实到","number","",1)+
                             field("damaged","破损","number",0))
        content+=panel("分批验收",receipt_ui)
        for x in cases:
            case_body=f'<p>{e(x["note"])}</p><p class="muted">{e(x["resolution"] or "等待质量复核")}</p>'
            if x["state"]=="open" and role=="quality":
                case_body+=make("resolve",field("resolution","复核结论"),case_id=x["id"])
            content+=panel(f'EX-{x["id"]:04d} · '+("待复核" if x["state"]=="open" else "已关闭"),case_body)
    return content


def fulfillment_view(s, role, token):
    sales, shipments = s["sales"], s["shipments"]
    content = ""
    lots = [x for x in s["requests"] if x["state"]=="closed"]
    lot_ids = {x["id"]:x for x in lots}
    balances = []
    for lot in lots:
        booked = [x for x in sales if x["request_id"]==lot["id"]]
        booked_ids = {x["id"] for x in booked}
        reserved = sum(x["qty"] for x in booked)
        sent = sum(x["qty"] for x in shipments if x["sale_id"] in booked_ids)
        balances.append((f'<a href="{e(link(role,rid=lot["id"]))}">RQ-{lot["id"]:04d}</a>',
                         e(lot["item"]),lot["qty"]-sent,reserved-sent,lot["qty"]-reserved))
    content += panel("批次库存",matrix(["入库来源","物料","在库","预留待发","可接单"],balances,
                     "暂没有可用批次：请先完成采购验收和关单。"),
                     "在库 = 合格入库 − 已发；可接单 = 在库 − 预留待发。")
    if role=="office" and lots:
        options = "".join(f'<option value="{x["id"]}">RQ-{x["id"]:04d} · {e(x["item"])}</option>' for x in lots)
        content += panel("客户下单",form(role,token,"sale",
                          f'<label>选择入库批次<select name="request_id">{options}</select></label>'+
                          field("customer","客户名称")+field("qty","订购数量","number",1,1)))
    if not sales:
        return content+panel("客户订单","<p class='empty'>暂无客户订单。</p>")
    for sale in sales:
        sid,rid=sale["id"],sale["request_id"]
        batches=[x for x in shipments if x["sale_id"]==sid]
        sent=sum(x["qty"] for x in batches)
        signed=sum(x["qty"] for x in batches if x["signed"])
        if not sent:
            state="未发货"
        elif signed==sale["qty"]:
            state="已签收"
        elif sent<sale["qty"]:
            state="部分已发出"
        else:
            state="已发出，待签收"
        body=f'<p>{e(lot_ids[rid]["item"])} · 订购 {sale["qty"]} 件 · 已发出 {sent} 件 · 已签收 {signed} 件</p>'
        rows=[]
        for ship in batches:
            follow="已签收" if ship["signed"] else "已发出，待签收"
            if role=="dispatch" and not ship["signed"]:
                follow+=form(role,token,"sign",request_id=rid,sale_id=sid,shipment_id=ship["id"])
            rows.append((e(ship["ref"]),ship["qty"],follow))
        body+=matrix(["发货批次","数量","状态"],rows,"还没发货。")
        if role=="warehouse" and sent<sale["qty"]:
            body+=form(role,token,"ship",field("ref","发货批次号")+field("qty","本批发货数量","number",sale["qty"]-sent,1),
                       request_id=rid,sale_id=sid)
        content+=panel(f'SO-{sid:04d} · {e(sale["customer"])} <span class="badge">{state}</span>',body)
    return content
