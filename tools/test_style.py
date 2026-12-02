"""Regression cases for OpenM3's declaration checks."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class DeclarationChecks(unittest.TestCase):
    def check_layout(self, source, ranges="all", suffix=".phs"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ("sample" + suffix)
            path.write_text(source)
            result = subprocess.run(
                ["php", Path(__file__).with_name("check_php_layout.php"), path, ranges],
                text=True, capture_output=True,
            )
            self.assertIn(result.returncode, (0, 1))
            self.assertEqual(bool(result.stderr), bool(result.returncode))
            return result.stderr.replace(str(path), "sample")

    def test_reflection_declaration(self):
        decl = '#[reflection.attribute(name: "orm.entry", target: "model")]\ndata struct Entry {\n}\n'
        self.assertIn("sample:2: document the role", self.check_layout(decl))
        self.assertEqual("", self.check_layout("/** Marks the root. */\n" + decl))
        self.assertEqual("", self.check_layout(decl, "1:1"))

    def test_body_threshold_and_markers(self):
        header = "public static function walk(): void\n{\n"
        short = header + "\tstep();\n" * 5 + "\t// commentary\n}\n"
        long = short.replace("// commentary", "step();")
        self.assertEqual("", self.check_layout(short))
        self.assertIn("sample:2: document the purpose", self.check_layout("/** METHODS */\n" + long))
        self.assertEqual("", self.check_layout("/** Walks the graph. */\n" + long))
        self.assertEqual("", self.check_layout(long, "5:1"))

    def test_both_heading_thresholds(self):
        def record(static_fields, fields, method=True):
            groups = ["\n".join(f"\tpublic static int $s{i};" for i in range(static_fields)),
                      "\n".join(f"\tpublic int $p{i};" for i in range(fields))]
            if method:
                groups.append("\tpublic function run(): void\n\t{\n\t}")
            return "/** Holds records. */\ndata class Record\n{\n" + "\n\n".join(groups) + "\n}\n"

        self.assertEqual("", self.check_layout(record(2, 2)))
        self.assertEqual("", self.check_layout(record(3, 3, method=False)))
        small = record(2, 2).replace("public int $p0", "/** PROPERTIES */\n\tpublic int $p0")
        self.assertIn("remove unexpected group heading", self.check_layout(small))
        large = record(3, 2)
        self.assertEqual(3, self.check_layout(large).count("before the first member"))
        for token, group in [("public static int $s0", "STATIC PROPERTIES"),
                             ("public int $p0", "PROPERTIES"), ("public function", "METHODS")]:
            large = large.replace(token, f"/** {group} */\n\t{token}", 1)
        self.assertEqual("", self.check_layout(large))
        misplaced = large.replace("/** PROPERTIES */", "/** Stores values. */\n\t/** PROPERTIES */")
        self.assertIn("before the first member", self.check_layout(misplaced))
        duplicate = large.replace("public int $p1", "/** PROPERTIES */\n\tpublic int $p1")
        self.assertIn("remove unexpected group heading", self.check_layout(duplicate))

    def test_class_order_spacing_and_changed_scope(self):
        source = """/** Holds callbacks. */
data struct Example {
	private function<void(int)> $callback;

	public static function run(): void
	{
		$description = 'public int $ignored;';
	}

	#[field(tag: "late")]
	public int $late;
}
"""
        self.assertIn("PROPERTIES members are out of order", self.check_layout(source))
        self.assertEqual("", self.check_layout(source, "7:1"))
        self.assertIn("out of order", self.check_layout(source, "11:1"))
        ordered = source.replace("public int $late;", "public static function finish(): void\n\t{\n\t}")
        self.assertEqual("", self.check_layout(ordered))
        joined = ordered.replace("$callback;\n\n", "$callback;\n")
        self.assertIn("with a blank line", self.check_layout(joined, "3:0"))

    def test_native_php_member_groups(self):
        source = """<?php
/** Holds a pair. */
class Pair
{
	use Helpers;

	/** CONSTANTS */
	const A = 1, B = 2;

	/** PROPERTIES */
	private int $one, $two;

	/** CONSTRUCTOR */
	public function __construct()
	{
	}

	/** DESTRUCTOR */
	public function __destruct()
	{
	}
}
"""
        self.assertEqual("", self.check_layout(source, suffix=".php"))
        swapped = source.replace("__construct()", "__destruct()", 1)
        self.assertIn("place /** DESTRUCTOR */", self.check_layout(swapped, suffix=".php"))

    def test_literal_and_class_constant(self):
        source = """<?php
function emit(): string
{
	return <<<CODE
class Fake {
    function fake() {
    }
}
CODE;
}
echo Example::class;
"""
        self.assertEqual("", self.check_layout(source, suffix=".php"))


if __name__ == "__main__":
    unittest.main()
