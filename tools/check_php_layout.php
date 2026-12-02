<?php

require_once __DIR__ . '/check_member_groups.php';

/** Find documentation attached through visibility modifiers, attributes and Simple C++'s data modifier. */
function has_declaration_comment(array $tokens, int $index): bool
{
	$depth = 0;
	while (--$index >= 0)
	{
		$token = $tokens[$index];
		$id = is_array($token) ? $token[0] : null;
		if ($token === ']') {
			$depth++;
		}
		if ($depth > 0) {
			if (($token === '[') || ($id === T_ATTRIBUTE)) {
				$depth--;
			}
			continue;
		}
		if (in_array($id, [T_WHITESPACE, T_FINAL, T_ABSTRACT, T_PUBLIC, T_PRIVATE, T_PROTECTED,
			T_STATIC, T_READONLY], true) || (($id === T_STRING) && ($token[1] === 'data'))) {
			continue;
		}
		if ($id !== T_DOC_COMMENT) {
			return false;
		}
		return !in_array(trim(substr($token[1], 3, -2)), MEMBER_GROUPS, true);
	}

	return false;
}

// Lex without parsing so Simple C++ declarations can share the PHP token scanner.
[$script, $path, $ranges] = $argv;
$changed = [];
$deletions = [];
if (($ranges !== 'all') && ($ranges !== ''))
{
	foreach (explode(',', $ranges) as $range) {
		[$start, $count] = array_map('intval', explode(':', $range));
		if ($count === 0) {
			$deletions[$start + 1] = true;
		}
		for ($i = $start; $i < $start + $count; $i++) {
			$changed[$i] = true;
		}
	}
}

$source = file_get_contents($path);
if ($source === false) {
	exit(1);
}
$lines = explode("\n", $source);
$fragment = str_ends_with($path, '.phs');
$tokens = token_get_all($fragment ? "<?php\n" . $source : $source);
$line = $fragment ? 0 : 1;
$failed = false;
$previous = null;
$previousIndex = null;
$functionIndex = null;
$bodies = [];
$depth = 0;
$codeLines = 0;
$named = false;
$lastCodeLine = 0;
$quoted = null;
$structure = [];
foreach ($tokens as $index => $token)
{
	$id = is_array($token) ? $token[0] : null;
	$text = is_array($token) ? $token[1] : $token;
	$start = $line;
	$line += substr_count($text, "\n");
	if ($id === T_START_HEREDOC) {
		$quoted = T_END_HEREDOC;
		continue;
	}
	if ($quoted !== null) {
		if (($id === $quoted) || (($id === null) && ($text === $quoted))) {
			$quoted = null;
			$lastCodeLine = $line;
		}
		continue;
	}
	if (($id === null) && (($text === '"') || ($text === '`'))) {
		$quoted = $text;
	}
	if (!in_array($id, [T_OPEN_TAG, T_CLOSE_TAG, T_INLINE_HTML, T_WHITESPACE], true)) {
		$structure[] = [$id, $text, $start];
	}
	if (in_array($id, [T_OPEN_TAG, T_CLOSE_TAG, T_INLINE_HTML, T_WHITESPACE, T_COMMENT, T_DOC_COMMENT], true)) {
		continue;
	}

	// Count distinct code lines, treating a multiline literal as one expression.
	if ($start !== $lastCodeLine) {
		$codeLines++;
	}
	$isType = in_array($id, [T_CLASS, T_INTERFACE, T_TRAIT, T_ENUM], true)
		|| (($id === T_STRING) && ($text === 'struct') && ($previous === T_STRING)
			&& ($tokens[$previousIndex][1] === 'data'));
	if (($ranges === 'all') || isset($changed[$start])) {
		if ($isType && !in_array($previous, [T_DOUBLE_COLON, T_NEW], true) && !has_declaration_comment($tokens, $index)) {
			fwrite(STDERR, "$path:$start: document the role of this type above its declaration\n");
			$failed = true;
		}
		if (($lastCodeLine !== $start) && preg_match('/^[\t]* /', $lines[$start - 1])) {
			fwrite(STDERR, "$path:$start: indent code with tabs\n");
			$failed = true;
		}
		if (($named) && ($text === '{') && (trim($lines[$start - 1]) !== '{')) {
			fwrite(STDERR, "$path:$start: put a named function's opening brace on its own line\n");
			$failed = true;
		}
	}
	if (($previous === T_FUNCTION) && ($id === T_STRING)) {
		$named = true;
		$functionIndex = $previousIndex;
	}
	if ($text === '{')
	{
		$depth++;
		if ($named) {
			$bodies[$depth] = [$tokens[$functionIndex][2] - (int)$fragment, $codeLines, $functionIndex];
		}
		$named = false;
	}
	if ($text === ';') {
		$named = false;
	}
	if ($text === '}')
	{
		if (isset($bodies[$depth]))
		{
			[$declaration, $openingCount, $indexOfFunction] = $bodies[$depth];
			$bodyLines = $codeLines - $openingCount - (int)($start !== $lastCodeLine);
			if (($bodyLines > 5) && (($ranges === 'all') || isset($changed[$declaration]))
				&& !has_declaration_comment($tokens, $indexOfFunction)) {
				fwrite(STDERR, "$path:$declaration: document the purpose of this function\n");
				$failed = true;
			}
			unset($bodies[$depth]);
		}
		$depth--;
	}
	if ($text !== '&') {
		$previous = $id;
		$previousIndex = $index;
	}
	$lastCodeLine = $line;
}
foreach (audit_member_groups($structure, $changed + $deletions, $ranges === 'all') as [$line, $message]) {
	fwrite(STDERR, "$path:$line: $message\n");
	$failed = true;
}
exit((int)$failed);
