<?php

const MEMBER_GROUPS = ['CONSTANTS', 'STATIC PROPERTIES', 'PROPERTIES', 'CONSTRUCTOR', 'DESTRUCTOR', 'METHODS', 'STATIC METHODS'];

/** Index matching delimiters so member scanning skips attributes, initializers, parameter lists and method bodies. */
function closing_delimiters(array $tokens): array
{
	$stack = [];
	$pairs = [];
	foreach ($tokens as $i => [$id, $text])
	{
		if (($id === T_ATTRIBUTE) || in_array($text, ['[', '(', '{'], true)) {
			$stack[] = $i;
		}
		elseif ($stack && in_array($text, [']', ')', '}'], true)) {
			$pairs[array_pop($stack)] = $i;
		}
	}

	return $pairs;
}

/** Classify the declaration header. A function-valued field still has a variable declarator. */
function member_group(array $header): array
{
	$static = false;
	$fields = 0;
	$constants = 0;
	$isConstant = false;
	foreach ($header as $i => [$id, $text])
	{
		if ($id === T_USE) {
			break;
		}
		if ($id === T_STATIC) {
			$static = true;
		}
		if ($id === T_CONST) {
			$isConstant = true;
		}
		if ($isConstant && ($text === '=')) {
			$constants++;
		}
		if ($id === T_VARIABLE) {
			$fields++;
		}
		if ($id === T_FUNCTION)
		{
			$j = $i + 1;
			if (($header[$j][1] ?? '') === '&') {
				$j++;
			}
			if (($header[$j + 1][1] ?? '') === '(') {
				return [match (strtolower($header[$j][1])) {
					'__construct' => 'CONSTRUCTOR',
					'__destruct' => 'DESTRUCTOR',
					default => $static ? 'STATIC METHODS' : 'METHODS',
				}, 1];
			}
		}
	}
	if ($isConstant) {
		return ['CONSTANTS', $constants];
	}
	return [$static ? 'STATIC PROPERTIES' : 'PROPERTIES', $fields];
}

/** Check the complete group layout when a direct member declaration, heading or boundary is edited. */
function audit_member_groups(array $tokens, array $changed, bool $all): array
{
	$pairs = closing_delimiters($tokens);
	$errors = [];
	foreach ($tokens as $i => [$id, $text, $typeLine])
	{
		$struct = ($text === 'struct') && (($tokens[$i - 1][1] ?? '') === 'data');
		if ((!$struct && ($id !== T_CLASS)) || (($tokens[$i + 1][0] ?? null) !== T_STRING)) {
			continue;
		}
		$open = $i + 2;
		while (isset($tokens[$open]) && ($tokens[$open][1] !== '{')) {
			$open++;
		}
		if (!isset($pairs[$open])) {
			continue;
		}

		$close = $pairs[$open];
		$previousEnd = $tokens[$open][2];
		$active = $all || isset($changed[$typeLine]);
		$members = [];
		$headings = [];
		$total = 0;
		for ($j = $open + 1; $j < $close;)
		{
			$start = $tokens[$j][2];
			$header = [];
			$markers = [];
			$first = $j;
			while ($j < $close)
			{
				[$kind, $value, $line] = $tokens[$j];
				if (($value === ';') || ($value === '{')) {
					break;
				}
				if ($kind === T_DOC_COMMENT && in_array(trim(substr($value, 3, -2)), MEMBER_GROUPS, true)) {
					$markers[$j] = $value;
				}
				if (!in_array($kind, [T_COMMENT, T_DOC_COMMENT, T_ATTRIBUTE], true)) {
					$header[] = $tokens[$j];
				}
				$j = ($pairs[$j] ?? $j) + 1;
			}
			for ($line = $previousEnd + 1; !$active && ($line <= $tokens[$j][2]); $line++) {
				$active = isset($changed[$line]);
			}
			$active = $active || isset($changed[$start]);
			[$group, $count] = member_group($header);
			if ($count > 0) {
				$headings[$group] = true;
				$total += $count;
			}
			$members[] = [$start, $previousEnd, $count ? $group : null, $markers, $first];
			$j = ($pairs[$j] ?? $j) + 1;
			$previousEnd = $tokens[$j - 1][2];
		}
		if (!$active && !isset($changed[$tokens[$close][2]])) {
			continue;
		}

		$large = (count($headings) > 2) && ($total > 5);
		$seen = [];
		$highest = -1;
		foreach ($members as [$line, $previousEnd, $group, $markers, $first])
		{
			$new = ($group !== null) && !isset($seen[$group]);
			$expected = ($large && $new) ? [$first => "/** $group */"] : [];
			if ($markers !== $expected) {
				$errors[] = [$line, $expected ? "place /** $group */ before the first member and its documentation" : 'remove unexpected group heading'];
			}
			if ($group === null) {
				continue;
			}
			$order = array_search($group, MEMBER_GROUPS, true);
			if ($order < $highest) {
				$errors[] = [$line, "$group members are out of order"];
			}
			if ($new && $seen && ($line <= $previousEnd + 1)) {
				$errors[] = [$line, "separate $group from the preceding group with a blank line"];
			}
			$highest = max($highest, $order);
			$seen[$group] = true;
		}
	}

	return $errors;
}
