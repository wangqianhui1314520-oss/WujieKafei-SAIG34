"""前端结构的不变量：静态白名单、路由表、页面内跳转。"""
import re
import unittest

import helpers  # noqa: F401

import server

WEB = helpers.ROOT / "web"


def read(name):
    return (WEB / name).read_text(encoding="utf-8")


def routes():
    """从 app.js 的路由表里取出每个角色的 (key, title, group)。"""
    app = read("app.js")
    out = {}
    for role in ("partner", "manager"):
        block = re.search(role + r":\s*\[(.*?)\n\s*\]", app, re.S)
        assert block, role
        out[role] = re.findall(r"key:\s*'(\w+)',\s*title:\s*'([^']+)',\s*group:\s*'([^']+)'", block.group(1))
    return out


class StaticAssetTest(unittest.TestCase):
    def test_index_references_are_whitelisted(self):
        html = read("index.html")
        refs = set(re.findall(r'(?:src|href)="(/[^"#?]*)"', html))
        self.assertIn("/ui.js", refs)
        for ref in sorted(refs):
            self.assertIn(ref, server.STATIC, ref)
            self.assertTrue((WEB / server.STATIC[ref][0]).is_file(), ref)

    def test_every_script_is_loaded(self):
        html = read("index.html")
        for f in sorted(WEB.glob("*.js")):
            self.assertIn('src="/%s"' % f.name, html, f.name)


class RouteTableTest(unittest.TestCase):
    def test_routes_are_complete_and_unique(self):
        table = routes()
        for role, items in table.items():
            keys = [k for k, _, _ in items]
            self.assertEqual(len(items), 6, role)
            self.assertEqual(len(set(keys)), len(keys), role)
            for key, title, group in items:
                self.assertTrue(key and title and group)

    def test_router_and_nav_read_the_same_table(self):
        app = read("app.js")
        self.assertIn("ROUTES[who.role].find", app)
        self.assertIn("ROUTES[s.who.role].forEach", app)

    def test_in_page_links_resolve(self):
        table = routes()
        known = {k for items in table.values() for k, _, _ in items}
        for f in sorted(WEB.glob("*.js")):
            for key in re.findall(r"href:\s*'#/(\w+)'", f.read_text(encoding="utf-8")):
                self.assertIn(key, known, "%s -> #/%s" % (f.name, key))


if __name__ == "__main__":
    unittest.main()
