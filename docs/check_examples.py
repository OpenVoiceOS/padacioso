"""Compare the README and docs/ with the source files and the tests.

The script reads the files as text and as syntax trees. It does not import
padacioso. It prints what it compared and exits 1 on a difference.
"""
import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
ERRORS = []


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def same(what, got, want):
    if got != want:
        ERRORS.append(f"{what}: docs {got!r}, source {want!r}")


def rows(page, first_header):
    """Cells of the body rows of each table whose first header is *first_header*."""
    found, inside = [], False
    for line in read(page).splitlines():
        if not line.startswith("|"):
            inside = False
            continue
        cells = [c.strip().replace("\\|", "|")
                 for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if cells[0] == first_header:
            inside = True
        elif inside and not set(cells[0]) <= set(":- "):
            found.append(cells)
    if not found:
        ERRORS.append(f"{page}: no table with the header {first_header!r}")
    return found


def code(text):
    return re.findall(r"`([^`]+)`", text)


def blocks(page, lang):
    return re.findall(rf"^```{lang}\n(.*?)^```", read(page), re.S | re.M)


ENGINE = ast.parse(read("padacioso/__init__.py"))
PLUGIN_TEXT = read("padacioso/opm.py")
PLUGIN = ast.parse(PLUGIN_TEXT)


def klass(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)


def function(cls, name):
    return next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)


def check_settings():
    want = {}
    for node in ast.walk(function(klass(PLUGIN, "PadaciosoPipeline"), "__init__")):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            call = node.values[0]
            if ast.unparse(call).startswith("self.config.get("):
                want[call.args[0].value] = repr(node.values[1].value)
    for node in ast.walk(PLUGIN):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "self.config.get":
            want.setdefault(node.args[0].value, "unset")
    for page in ("README.md", "docs/pipeline.md"):
        got = {code(r[0])[0]: (code(r[1])[0] if code(r[1]) else r[1].split()[0])
               for r in rows(page, "Key")}
        same(f"{page} settings", got, want)
        print(f"{page}: {len(got)} settings and defaults")
    for block in blocks("README.md", "json"):
        section = json.loads(block)["intents"]["ovos-padacioso-pipeline-plugin"]
        for key, value in section.items():
            expected = False if want[key] == "unset" else ast.literal_eval(want[key])
            same(f"README.md json {key}", value, expected)


def check_entry_point():
    points = tomllib.loads(read("pyproject.toml"))["project"]["entry-points"]["opm.pipeline"]
    (name, target), = points.items()
    stages = [f"{name}-{level}" for level in ("high", "medium", "low")]
    table = {r[0]: code(r[1]) for r in rows("docs/pipeline.md", "Item")}
    same("entry point group", table["Entry point group"], ["opm.pipeline"])
    same("entry point name", table["Entry point name"], [name])
    same("class", table["Class"], [target])
    same("stage IDs", table["Stage IDs"], stages)
    same("settings section", table["Settings section"], [f"intents.{name}"])
    listed = re.findall(r"^- `(ovos-padacioso[^`]*)`$", read("README.md"), re.M)
    same("README.md stage IDs", listed, stages)
    print(f"entry point {name} and {len(stages)} stage IDs")


def check_topics():
    want = set()
    for node in ast.walk(function(klass(PLUGIN, "PadaciosoPipeline"), "__init__")):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "self.bus.on":
            topic = node.args[0]
            if isinstance(topic, ast.Constant):
                want.add(topic.value)
            else:  # SpecMessage.INTENT_DISABLE.value
                want.add("ovos." + topic.value.attr.lower().replace("_", "."))
    table = rows("docs/bus-messages.md", "Message")
    same("bus messages", {code(r[0])[0] for r in table}, want)
    strings = {n.value for n in ast.walk(PLUGIN) if isinstance(n, ast.Constant)}
    for row in table + rows("docs/bus-messages.md", "Field"):
        for field in code(row[1] if row[0].startswith(("`ovos.", "`padatious:", "`detach"))
                          else row[0]):
            if field not in strings:
                ERRORS.append(f"bus field {field!r} is not in opm.py")
    print(f"docs/bus-messages.md: {len(table)} messages and their fields")


def signature(node):
    args = node.args.args[1:]
    defaults = [None] * (len(args) - len(node.args.defaults)) + node.args.defaults
    return ", ".join(a.arg if d is None else f"{a.arg}={ast.unparse(d)}"
                     for a, d in zip(args, defaults))


def check_methods():
    container = klass(ENGINE, "IntentContainer")
    want = {f"{n.name}({signature(n)})" for n in container.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
    want.add(f"IntentContainer({signature(function(container, '__init__'))})")
    got = {code(r[0])[0] for r in rows("docs/python-api.md", "Call")}
    same("IntentContainer methods", got, want)
    print(f"docs/python-api.md: {len(got)} signatures")


def check_numbers():
    text = read("padacioso/__init__.py")
    limit = re.search(r"^MAX_EXPANSIONS = (\d+)", text, re.M).group(1)
    words = re.search(r"self\.max_words = (\d+)", PLUGIN_TEXT).group(1)
    missing = re.search(r"slot_context,\s*typed, (0\.\d+)\)", text).group(1)
    wrong = re.search(r"penalty \+= (0\.\d+)\n", text).group(1)
    base, scale = re.search(r"round\((0\.\d+) \+ (0\.\d+) \* ratio", text).groups()
    fuzzy = float(re.search(r"self\._fuzzy_score\(query, s, (0\.\d+)\)", text).group(1))
    star, slot = (re.search(rf'if "{mark}" in s:.*\n\s+fuzzy_penalty \+= (0\.\d+)', text).group(1)
                  for mark in (r"\*", r"\{"))
    char = re.search(r"diff \* (0\.\d+)", text).group(1)
    loose = f"{fuzzy + float(star):.2f}"
    table = [code(r[1])[0] for r in rows("docs/matching.md", "Cause")]
    same("confidence table", table,
         [f"-{missing}", f"-{wrong}", f"-({base} + {scale} * s)"])
    for page, phrase in (("docs/templates.md", f"which is {limit}."),
                         ("docs/matching.md",
                          f"{loose}, plus {slot} when the variant has a slot, plus {char} "),
                         ("docs/prerelease-quirks.md", f"{limit} by default"),
                         ("docs/prerelease-quirks.md",
                          f"from {base} to {float(base) + float(scale):.2f}"),
                         ("docs/pipeline.md", f"of {words} words or more")):
        if phrase not in read(page):
            ERRORS.append(f"{page}: missing {phrase!r}")
    print(f"limits {limit} and {words}, penalties {missing}, {wrong}, {base}+{scale}, "
          f"fuzzy {loose}, {slot}, {char}")


def literals(tree):
    """Each list, string and dict literal of a test file, as a value."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Constant, ast.Dict)):
            try:
                out.append(ast.literal_eval(node))
            except ValueError:
                pass
    return out


def test_results():
    """utterance -> the values that test_padacioso.py asserts for it."""
    want = {}
    for node in ast.walk(ast.parse(read("test/test_padacioso.py"))):
        if not isinstance(node, ast.FunctionDef):
            continue
        last = {}
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call) \
                    and ast.unparse(stmt.value.func).endswith(".calc_intent"):
                last[stmt.targets[0].id] = ast.literal_eval(stmt.value.args[0])
            call = getattr(stmt, "value", None)
            if not (isinstance(stmt, ast.Expr) and isinstance(call, ast.Call)
                    and ast.unparse(call.func) == "self.assertEqual"):
                continue
            left, right = call.args[0], call.args[1]
            try:
                value = ast.literal_eval(right)
            except ValueError:
                continue
            key = None
            if isinstance(left, ast.Subscript):
                key, left = left.slice.value, left.value
            if isinstance(left, ast.Call) and ast.unparse(left.func).endswith(".calc_intent"):
                utterance = ast.literal_eval(left.args[0])
            elif isinstance(left, ast.Name) and left.id in last:
                utterance = last[left.id]
            else:
                continue
            want.setdefault(utterance, {}).update(value if key is None else {key: value})
    return want


def keyword_results():
    """utterance -> the name that test_required_keywords.py asserts for it,
    for calls with the default keywords and no sibling intent."""
    tree = ast.parse(read("test/test_required_keywords.py"))
    names = {n.targets[0].id: n.value.value for n in tree.body
             if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)}
    want = {}
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and ast.unparse(call.func)
                in ("self.assertEqual", "self.assertIsNone")):
            continue
        got = call.args[0]
        if isinstance(got, ast.Call) and ast.unparse(got.func) == "container_match" \
                and len(got.args) == 1 and not got.keywords:
            want[got.args[0].value] = (names[call.args[1].id]
                                       if call.func.attr == "assertEqual" else None)
    return want


def check_examples():
    results = test_results()
    keywords = keyword_results()
    sources = [literals(ast.parse(read(f"test/{f}.py")))
               for f in ("test_padacioso", "test_required_keywords", "test_pipeline")]
    known = [v for values in sources for v in values]
    compared = 0
    for page in PAGES:
        name = str(page.relative_to(ROOT))
        for block in blocks(name, "python"):
            # registrations must be the ones that a test makes
            for node in ast.walk(ast.parse(block)):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in ("add_intent", "add_entity", "require_keywords"):
                    values = ast.literal_eval(node.args[1])
                    if values not in known:
                        ERRORS.append(f"{name}: no test registers {values}")
            pairs = re.findall(r"^container\.calc_intent\((\".*?\")\)(\[\"name\"\])?\n# (.+)$",
                               block, re.M)
            for utterance, only_name, shown in pairs:
                utterance = ast.literal_eval(utterance)
                shown = ast.literal_eval(shown)
                if name == "docs/python-api.md":
                    same(f"{name} {utterance!r}", shown,
                         keywords.get(utterance, "no assertion"))
                else:
                    asserted = results.get(utterance)
                    if asserted is None:
                        ERRORS.append(f"{name}: no test asserts {utterance!r}")
                        continue
                    for key, value in asserted.items():
                        same(f"{name} {utterance!r} {key}", shown.get(key), value)
                compared += 1
    print(f"{compared} printed results compared with the test assertions")


def check_expansions():
    want = {}
    for node in ast.walk(ast.parse(read("test/test_padacioso.py"))):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "self.assertEqual" \
                and ast.unparse(node.args[0]).startswith("self._samples("):
            expected = node.args[1]
            if isinstance(expected, ast.Call):  # sorted([...])
                expected = expected.args[0]
            want[ast.literal_eval(node.args[0].args[0])] = sorted(ast.literal_eval(expected))
    table = rows("docs/templates.md", "Template")
    for row in table:
        template = code(row[0])[0]
        same(f"expansion of {template!r}", sorted(code(row[1])), want.get(template))
    print(f"docs/templates.md: {len(table)} expansions")


def check_plugin_example():
    page = read("docs/pipeline.md")
    test = read("test/test_pipeline.py")
    typed = read("test/test_typed_slot_binding.py")
    for block in blocks("docs/pipeline.md", "python"):
        for node in ast.walk(ast.parse(block)):
            if isinstance(node, ast.Dict):
                for value in ast.literal_eval(node).values():
                    for item in value if isinstance(value, list) else [value]:
                        if isinstance(item, str) and f'"{item}"' not in test:
                            ERRORS.append(f"docs/pipeline.md: no test sends {item!r}")
    for comment in re.findall(r"print\(intent\.\w+\)\s+# (.+)$", page, re.M):
        shown = comment.replace("'", '"')
        if shown not in test:
            ERRORS.append(f"docs/pipeline.md: no test asserts {comment}")
    for phrase in ("set a timer for {number:amount} minutes",
                   "set a timer for about twenty minutes", "about twenty", "twenty"):
        if f"`{phrase}`" not in page or f'"{phrase}"' not in typed:
            ERRORS.append(f"typed slot example: {phrase!r} differs from the test")
    print("docs/pipeline.md: plugin example and typed slot example")


def check_index():
    want = {p.name for p in PAGES if p.parent.name == "docs" and p.name != "index.md"}
    same("docs/index.md pages",
         set(re.findall(r"\]\(([\w-]+\.md)\)", read("docs/index.md"))), want)
    same("README.md pages",
         set(re.findall(r"\]\(docs/([\w-]+\.md)\)", read("README.md"))), want)
    print(f"{len(want)} pages linked from the index and the README")


for check in (check_settings, check_entry_point, check_topics, check_methods,
              check_numbers, check_examples, check_expansions, check_plugin_example,
              check_index):
    check()

for error in ERRORS:
    print("FAIL", error)
print(f"differences: {len(ERRORS)}")
sys.exit(1 if ERRORS else 0)
