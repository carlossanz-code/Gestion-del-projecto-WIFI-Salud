"""Configura el Project existente del grupo B. Requiere gh autenticado y permiso project.
Uso: python3 configurar_project.py NUMERO
No crea proyectos ni solicita claves. No modifica tareas ajenas al grupo.
"""
import json
import subprocess
import sys
import unicodedata

OWNER = "carlossanz-code"
REPO = "Gestion-del-projecto-WIFI-Salud"
PLAN = {
    1: ([1, 2, 3, 4], "2026-12-07", "2026-12-11"),
    2: ([5, 9, 10], "2026-12-14", "2026-12-18"),
    3: ([11, 12, 13], "2027-01-07", "2027-01-13"),
}
def gh(*args, payload=None):
    p = subprocess.run(["gh", *args], input=json.dumps(payload) if payload is not None else None,
                       text=True, capture_output=True, check=True)
    return json.loads(p.stdout)

def gql(query, **variables):
    result = gh("api", "graphql", "--input", "-", payload={"query":query,"variables":variables})
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    return result["data"]

FIELD = """... on ProjectV2Field { id name dataType }
... on ProjectV2IterationField { id name dataType configuration {
iterations { id title startDate duration } completedIterations { id title startDate duration } } }
... on ProjectV2SingleSelectField { id name dataType options { id name } }"""
def fields(pid):
    return gql("query($id:ID!){node(id:$id){... on ProjectV2 {fields(first:100){nodes{"+FIELD+"}}}}}", id=pid)["node"]["fields"]["nodes"]
def normalized(s):
    return "".join(c for c in unicodedata.normalize("NFKD",s.lower()) if not unicodedata.combining(c))
def main():
    if len(sys.argv)!=2 or not sys.argv[1].isdigit():
        raise SystemExit("Uso: python3 configurar_project.py NUMERO")
    number=int(sys.argv[1])
    d=gql("""query($owner:String!,$repo:String!,$n:Int!){
    viewer{login} user(login:$owner){projectV2(number:$n){id title url closed repositories(first:100){nodes{nameWithOwner}}}}
    repository(owner:$owner,name:$repo){id nameWithOwner}
    }""", owner=OWNER,repo=REPO,n=number)
    if d["viewer"]["login"]!=OWNER:
        raise SystemExit("Inicia sesión con carlossanz-code antes de continuar.")
    p=d["user"]["projectV2"]
    if not p or p["closed"]:
        raise SystemExit("No se encontró un Project abierto con ese número.")
    rid=d["repository"]["id"]
    linked=any(r["nameWithOwner"].lower()==(OWNER+"/"+REPO).lower() for r in p["repositories"]["nodes"])
    title=normalized(p["title"])
    if not linked and not ("wifi" in title and ("salut" in title or "salud" in title)):
        raise SystemExit("El título no identifica WiFi Salut y el Project no está vinculado al repositorio.")
    pid=p["id"]
    print("Project:",p["title"],p["url"])
    f={x["name"].casefold():x for x in fields(pid)}
    expected={"sprint":"ITERATION","data inici":"DATE","data fi":"DATE"}
    for key, typ in expected.items():
        if key in f and f[key]["dataType"]!=typ:
            raise SystemExit("Campo existente con tipo distinto: "+key+". Revisar manualmente; no se borra nada.")
    if "sprint" in f:
        its=f["sprint"]["configuration"]
        existing=its["iterations"]+its["completedIterations"]
        for n,(_,start,end) in PLAN.items():
            if not any(x["startDate"]==start for x in existing):
                raise SystemExit("Sprint existente con fechas diferentes. Ajusta el calendario en el Project antes de ejecutar; no se sobrescribe.")
    if not linked:
        gql("mutation($p:ID!,$r:ID!){linkProjectV2ToRepository(input:{projectId:$p,repositoryId:$r}){repository{id}}}",p=pid,r=rid)
    for name,typ in [("Sprint","ITERATION"),("Data inici","DATE"),("Data fi","DATE")]:
        if name.casefold() in f: continue
        data={"projectId":pid,"name":name,"dataType":typ}
        if typ=="ITERATION":
            data["iterationConfiguration"]={"startDate":"2026-12-07","duration":5,
                "iterations":[{"title":"Sprint "+str(n),"startDate":start,"duration":7 if n==3 else 5} for n,(_,start,end) in PLAN.items()]}
        gql("mutation($in:CreateProjectV2FieldInput!){createProjectV2Field(input:$in){projectV2Field{... on ProjectV2Field{id} ... on ProjectV2IterationField{id}}}}", **{"in":data})
    f={x["name"].casefold():x for x in fields(pid)}
    conf=f["sprint"]["configuration"]
    it={x["startDate"]:x["id"] for x in conf["iterations"]+conf["completedIterations"]}
    for n,(numbers,start,end) in PLAN.items():
        if start not in it: raise RuntimeError("No se encontró la iteración "+start)
        for issue in numbers:
            info=gh("api","repos/"+OWNER+"/"+REPO+"/issues/"+str(issue))
            if info["state"]!="open" or "pull_request" in info:
                raise RuntimeError("Incidencia inesperada: "+str(issue))
            item=gql("mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}",p=pid,c=info["node_id"])["addProjectV2ItemById"]["item"]["id"]
            for field,value in [("sprint",{"iterationId":it[start]}),("data inici",{"date":start}),("data fi",{"date":end})]:
                gql("mutation($in:UpdateProjectV2ItemFieldValueInput!){updateProjectV2ItemFieldValue(input:$in){projectV2Item{id}}}",**{"in":{"projectId":pid,"itemId":item,"fieldId":f[field]["id"],"value":value}})
            print("Configurada incidencia #"+str(issue))
    print("Configuradas las 10 incidencias. Revisar la vista y los colaboradores en GitHub:",p["url"])
if __name__=="__main__":
    try: main()
    except subprocess.CalledProcessError as e:
        sys.exit(e.stderr or "Error de GitHub CLI")
