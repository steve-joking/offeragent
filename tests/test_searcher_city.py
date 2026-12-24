import unittest

from src.searcher import CITY_CODES, build_search_urls, resolve_city_code


class CityFilterTest(unittest.TestCase):
    def test_no_city_keeps_original_url(self):
        urls = build_search_urls(["Java后端"])
        self.assertEqual(len(urls), 1)
        self.assertEqual(urls[0]["url"], "https://sou.zhaopin.com/?kw=Java%E5%90%8E%E7%AB%AF")
        self.assertNotIn("jl=", urls[0]["url"])

    def test_city_name_appended_as_jl(self):
        urls = build_search_urls(["Java后端", "Python"], "杭州")
        self.assertEqual(len(urls), 2)
        self.assertTrue(urls[0]["url"].endswith("&jl=653"))
        self.assertTrue(urls[1]["url"].endswith("&jl=653"))
        self.assertEqual(urls[1]["platform"], "zhaopin")
        self.assertEqual(urls[1]["keyword"], "Python")

    def test_city_with_suffix_and_numeric_code(self):
        self.assertEqual(resolve_city_code("杭州市"), "653")
        self.assertEqual(resolve_city_code("北京"), "530")
        self.assertEqual(resolve_city_code("530"), "530")
        self.assertEqual(resolve_city_code(""), "")

    def test_unknown_city_falls_back_to_nationwide(self):
        urls = build_search_urls(["Java"], "不存在的城市")
        self.assertNotIn("jl=", urls[0]["url"])
        self.assertEqual(urls[0]["url"], build_search_urls(["Java"])[0]["url"])

    def test_city_code_table_is_well_formed(self):
        self.assertGreaterEqual(len(CITY_CODES), 20)
        for name, code in CITY_CODES.items():
            self.assertTrue(name and code.isdigit(), (name, code))


if __name__ == "__main__":
    unittest.main()
