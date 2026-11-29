<?php

declare(strict_types=1);

final class Materializer
{
    private const TARGETS = [
        'pwa',
        'webview-win',
        'webview-mac',
        'webview-linux',
        'webview-ios',
        'webview-android',
    ];

    public static function main(array $argv): int
    {
        $options = self::parseArgs($argv);
        if (isset($options['template'])) {
            throw new RuntimeException('The --template option was removed. Open M3 materialization is component-graph based.');
        }
        $repoRoot = dirname(__DIR__);
        $appRoot = self::resolvePath($repoRoot, $options['app'] ?? 'samples/hello_world');
        $targets = isset($options['all']) ? self::TARGETS : [($options['target'] ?? 'pwa')];

        foreach ($targets as $target) {
            self::materializeTarget($repoRoot, $appRoot, $target);
        }

        return 0;
    }

    private static function materializeTarget(string $repoRoot, string $appRoot, string $target): void
    {
        if (!in_array($target, self::TARGETS, true)) {
            throw new RuntimeException("Unknown target: {$target}");
        }

        $materialization = self::readJson($repoRoot . '/materializers/materialization.json');
        $materializationName = (string)($materialization['name'] ?? 'base');
        if (!in_array($target, $materialization['targets'] ?? [], true)) {
            throw new RuntimeException("Materialization {$materializationName} does not support target {$target}");
        }

        $app = self::readJson($appRoot . '/app.dp.json');
        $capabilities = self::readJson($appRoot . '/app.capabilities.json');
        [$uiSource, $uiSources] = self::readUiDefinition($appRoot, 'main');
        $modelSources = self::readModelDefinitions($appRoot);
        $processSources = self::readProcessDefinitions($appRoot);
        $processManifest = self::buildProcessManifest($processSources);
        $layers = self::collectLayers($repoRoot, $appRoot, $target);
        $uiRenderers = self::collectUiRenderers($layers);
        $uiIr = [
            'kind' => 'descriptive-ui-ir',
            'version' => 1,
            'source' => 'src/ui/main/ui.json',
            'ui' => $uiSource['ui'] ?? 'main',
            'appShell' => $uiSource['appShell'] ?? new stdClass(),
            'viewModel' => $uiSource['viewModel'] ?? new stdClass(),
            'components' => $uiSource['components'] ?? new stdClass(),
            'uiStates' => $uiSource['uiStates'] ?? new stdClass(),
            'root' => $uiSource['root'] ?? null,
        ];
        $uiIr = self::materializeAppShell($uiIr, $uiRenderers);
        [$uiIr, $uiPatches] = self::applyUiPatches($uiIr, $appRoot, $target);
        [$uiIr, $uiPageTemplates] = self::splitUiPagesIntoTemplates($uiIr);

        $buildRoot = $appRoot . '/.generated/build/' . $target;
        self::ensureCleanDir($buildRoot);

        $context = self::buildContext($app, $capabilities, $uiSource, $uiIr, $processManifest, $materialization, $materializationName, $target);
        $plan = self::buildPlan($layers, $target);
        $written = [];
        $overwritten = [];

        foreach ($plan as $relativePath => $entry) {
            $outputRelative = self::outputPathForTemplatePath(self::renderTemplate($relativePath, $context));
            $outputPath = $buildRoot . '/' . $outputRelative;
            self::ensureDir(dirname($outputPath));
            $content = file_get_contents($entry['path']);
            if ($content === false) {
                throw new RuntimeException('Failed to read template: ' . $entry['path']);
            }
            $content = self::renderTemplate($content, $context);
            file_put_contents($outputPath, $content);
            $written[] = $outputRelative;
            if (count($entry['sources']) > 1) {
                $overwritten[$outputRelative] = $entry['sources'];
            }
        }

        foreach (self::materializeDescriptiveJsRuntime($repoRoot, $buildRoot) as $runtimeFile) {
            $written[] = $runtimeFile;
        }

        foreach (self::materializeBackendModels($buildRoot, $modelSources) as $backendFile) {
            $written[] = $backendFile;
        }

        foreach (self::materializeProcesses($buildRoot, $processManifest) as $processFile) {
            $written[] = $processFile;
        }

        foreach (self::materializeUiPageTemplates($buildRoot, $uiPageTemplates) as $pageTemplateFile) {
            $written[] = $pageTemplateFile;
        }

        if ($target === 'pwa') {
            foreach (self::materializeUiStateEntrypoints($buildRoot, $uiIr) as $entrypointFile) {
                $written[] = $entrypointFile;
            }
        }

        if ($target !== 'pwa') {
            foreach (self::mirrorDirectory($buildRoot . '/app', $buildRoot . '/host/app') as $mirroredFile) {
                $written[] = $mirroredFile;
            }
            sort($written);
        }

        $overwritten = self::relativeSourcePaths($overwritten, $repoRoot);

        $manifest = [
            'kind' => 'descriptive-materialization-manifest',
            'version' => 1,
            'app' => $app['name'] ?? basename($appRoot),
            'target' => $target,
            'materialization' => $materializationName,
            'materializationVersion' => $materialization['version'] ?? null,
            'runtime' => $materialization['runtime'] ?? null,
            'sourceFiles' => array_merge([
                'app.dp.json',
                'app.capabilities.json',
            ], $uiSources, array_map(static fn(array $model): string => $model['source'], $modelSources), array_map(static fn(array $process): string => $process['source'], $processSources), array_map(static fn(array $patch): string => $patch['source'], $uiPatches)),
            'uiSources' => $uiSources,
            'uiRenderers' => $uiRenderers,
            'uiPatches' => $uiPatches,
            'layers' => array_map(static fn(array $layer): array => array_filter([
                'kind' => $layer['kind'],
                'selector' => $layer['selector'],
                'path' => self::relativeTo($repoRoot, $layer['path']),
                'pathMappings' => isset($layer['pathMappings']) ? self::displayPathMappings($layer['pathMappings']) : null,
                'component' => isset($layer['component']) ? self::manifestComponent($layer['component'], $repoRoot) : null,
            ], static fn($value): bool => $value !== null), $layers),
            'overwrittenFiles' => $overwritten,
            'generatedFiles' => $written,
        ];

        file_put_contents($buildRoot . '/materialization.manifest.json', self::json($manifest));
        self::ensureDir($appRoot . '/.generated/diagnostics');
        file_put_contents($appRoot . '/.generated/diagnostics/materialization-' . $target . '.json', self::json([
            'ok' => true,
            'target' => $target,
            'generatedFiles' => count($written),
            'overwrittenFiles' => array_keys($overwritten),
        ]));

        echo "materialized {$target} -> " . self::relativeTo(getcwd(), $buildRoot) . PHP_EOL;
    }

    private static function relativeSourcePaths(array $overwritten, string $repoRoot): array
    {
        foreach ($overwritten as $outputPath => $sources) {
            foreach ($sources as $index => $source) {
                $source['path'] = self::relativeTo($repoRoot, $source['path']);
                $sources[$index] = $source;
            }
            $overwritten[$outputPath] = $sources;
        }
        return $overwritten;
    }

    private static function manifestComponent(array $component, string $repoRoot): array
    {
        $manifest = $component;
        if (isset($manifest['root']) && is_string($manifest['root'])) {
            $manifest['root'] = self::relativeTo($repoRoot, $manifest['root']);
        }
        return $manifest;
    }

    private static function readModelDefinitions(string $appRoot): array
    {
        $modelRoot = $appRoot . '/src/model';
        if (!is_dir($modelRoot)) {
            return [];
        }

        $models = [];
        foreach (self::listFiles($modelRoot) as $path) {
            if (!str_ends_with($path, '.json')) {
                continue;
            }
            $source = 'src/model/' . self::relativeTo($modelRoot, $path);
            $definition = self::readJson($path);
            $definition['source'] = $source;
            $models[] = $definition;
        }
        return $models;
    }

    private static function readProcessDefinitions(string $appRoot): array
    {
        $processRoot = $appRoot . '/src/processes';
        if (!is_dir($processRoot)) {
            return [];
        }

        $processes = [];
        foreach (self::listFiles($processRoot) as $path) {
            if (!str_ends_with($path, '.json')) {
                continue;
            }
            $source = 'src/processes/' . self::relativeTo($processRoot, $path);
            $definition = self::readJson($path);
            $definition['source'] = $source;
            $processes[] = $definition;
        }
        return $processes;
    }

    private static function readUiDefinition(string $appRoot, string $uiName): array
    {
        $uiRoot = $appRoot . '/src/ui/' . $uiName;
        $entrySource = 'src/ui/' . $uiName . '/ui.json';
        if (!is_dir($uiRoot)) {
            throw new RuntimeException("Missing UI folder: src/ui/{$uiName}");
        }

        $bySource = [];
        foreach (self::listFiles($uiRoot) as $path) {
            if (!str_ends_with($path, '.json')) {
                continue;
            }
            $relative = self::relativeTo($uiRoot, $path);
            if (str_starts_with($relative, 'patches/')) {
                continue;
            }
            $source = 'src/ui/' . $uiName . '/' . $relative;
            $definition = self::readJson($path);
            $definition['source'] = $source;
            $bySource[$source] = $definition;
        }

        if (!isset($bySource[$entrySource])) {
            throw new RuntimeException("Missing UI entry definition: {$entrySource}");
        }

        $usedSources = [];
        $definition = self::resolveUiIncludes($bySource[$entrySource], $entrySource, $bySource, [], $usedSources);
        $sources = array_keys($usedSources);
        sort($sources);
        return [$definition, $sources];
    }

    private static function resolveUiIncludes(mixed $node, string $source, array $bySource, array $stack, array &$usedSources): mixed
    {
        if (!is_array($node)) {
            return $node;
        }

        $usedSources[$source] = true;
        if (isset($node['src'])) {
            if (!is_string($node['src']) || $node['src'] === '') {
                throw new RuntimeException('UI include src must be a non-empty string.');
            }
            $targetSource = self::resolveUiIncludeSource($source, $node['src']);
            if (!isset($bySource[$targetSource])) {
                throw new RuntimeException("Unable to resolve UI include {$node['src']} from {$source}.");
            }
            if (in_array($targetSource, $stack, true)) {
                throw new RuntimeException('Circular UI include detected: ' . implode(' -> ', array_merge($stack, [$targetSource])));
            }
            $included = self::resolveUiIncludes($bySource[$targetSource], $targetSource, $bySource, array_merge($stack, [$source, $targetSource]), $usedSources);
            unset($included['source']);
            $local = $node;
            unset($local['src']);
            $node = array_replace_recursive($included, $local);
        }

        foreach ($node as $key => $value) {
            if ($key === 'source' || $key === 'includedFrom') {
                continue;
            }
            $node[$key] = self::resolveUiIncludes($value, $source, $bySource, $stack, $usedSources);
        }

        return $node;
    }

    private static function resolveUiIncludeSource(string $source, string $include): string
    {
        $include = self::normalizeSlashes($include);
        if (!str_ends_with($include, '.json')) {
            $include .= '.json';
        }
        if (str_starts_with($include, 'src/ui/')) {
            return self::normalizeRelativePath($include);
        }
        $base = $source !== '' ? dirname($source) : 'src/ui/main';
        return self::normalizeRelativePath($base . '/' . $include);
    }

    private static function buildProcessManifest(array $processes): array
    {
        $bySource = [];
        foreach ($processes as $process) {
            if (isset($process['source'])) {
                $bySource[$process['source']] = $process;
            }
        }

        $manifestProcesses = [];
        foreach ($processes as $process) {
            if (!isset($process['process'])) {
                continue;
            }
            $processId = self::requiredDottedName($process['process'], 'process');
            if (isset($manifestProcesses[$processId])) {
                throw new RuntimeException("Duplicate process definition: {$processId}");
            }
            $process = self::resolveProcessIncludes($process, (string)($process['source'] ?? ''), $bySource, []);
            $process['process'] = $processId;
            $process['version'] = $process['version'] ?? 1;
            $process['steps'] = $process['steps'] ?? new stdClass();
            $manifestProcesses[$processId] = $process;
        }
        ksort($manifestProcesses);
        return [
            'kind' => 'openm3-process-manifest',
            'version' => 1,
            'runtime' => 'openm3-process-runtime-v1',
            'processes' => $manifestProcesses,
        ];
    }

    private static function resolveProcessIncludes(array $node, string $source, array $bySource, array $stack): array
    {
        if (isset($node['src'])) {
            if (!is_string($node['src']) || $node['src'] === '') {
                throw new RuntimeException('Process include src must be a non-empty string.');
            }
            $targetSource = self::resolveProcessIncludeSource($source, $node['src']);
            if (!isset($bySource[$targetSource])) {
                throw new RuntimeException("Unable to resolve process include {$node['src']} from {$source}.");
            }
            if (in_array($targetSource, $stack, true)) {
                throw new RuntimeException('Circular process include detected: ' . implode(' -> ', array_merge($stack, [$targetSource])));
            }
            $included = self::resolveProcessIncludes($bySource[$targetSource], $targetSource, $bySource, array_merge($stack, [$targetSource]));
            unset($included['process'], $included['source']);
            $local = $node;
            unset($local['src']);
            $node = array_replace_recursive($included, $local);
            $node['includedFrom'] = $targetSource;
        }

        if (isset($node['steps'])) {
            if (!is_array($node['steps'])) {
                throw new RuntimeException("Process steps must be an object in {$source}.");
            }
            foreach ($node['steps'] as $stepName => $step) {
                self::requiredIdentifier((string)$stepName, 'process step');
                if (!is_array($step)) {
                    throw new RuntimeException("Process step {$stepName} must be an object in {$source}.");
                }
                $node['steps'][$stepName] = self::resolveProcessIncludes($step, $source, $bySource, $stack);
            }
        }

        return $node;
    }

    private static function resolveProcessIncludeSource(string $source, string $include): string
    {
        $include = self::normalizeSlashes($include);
        if (!str_ends_with($include, '.json')) {
            $include .= '.json';
        }
        if (str_starts_with($include, 'src/processes/')) {
            return self::normalizeRelativePath($include);
        }
        $base = $source !== '' ? dirname($source) : 'src/processes';
        return self::normalizeRelativePath($base . '/' . $include);
    }


    private static function splitUiPagesIntoTemplates(array $uiIr): array
    {
        $root = $uiIr['root'] ?? null;
        if (!is_array($root) || !is_array($root['children'] ?? null)) {
            return [$uiIr, []];
        }

        $pageTemplates = [];
        $children = [];
        $outletInserted = false;
        foreach ($root['children'] as $child) {
            $stateId = self::uiPageStateId($child);
            if ($stateId === null) {
                $children[] = $child;
                continue;
            }

            if (!$outletInserted) {
                $children[] = [
                    'type' => 'pageOutlet',
                    'id' => 'openm3_page_outlet',
                    'placeholder' => 'Loading page...',
                ];
                $outletInserted = true;
            }

            unset($child['show']);
            $pageTemplates[$stateId] = [
                'src' => './ui/main/pages/' . $stateId . '.template.js',
                'root' => $child,
            ];
        }

        if ($pageTemplates === []) {
            return [$uiIr, []];
        }

        $root['children'] = $children;
        $uiIr['root'] = $root;
        $uiIr['pageTemplates'] = [];
        foreach ($pageTemplates as $stateId => $template) {
            $uiIr['pageTemplates'][$stateId] = [
                'src' => $template['src'],
                'strategy' => 'dynamic-import-on-demand',
            ];
        }
        return [$uiIr, $pageTemplates];
    }

    private static function materializeAppShell(array $uiIr, array $uiRenderers): array
    {
        $appShell = is_array($uiIr['appShell'] ?? null) ? $uiIr['appShell'] : [];
        if (is_array($uiIr['root'] ?? null)) {
            $uiIr['root'] = self::applyAppInnerContainer($uiIr['root'], $appShell);
            $uiIr['root'] = self::expandUiRenderNode($uiIr['root'], $appShell, $uiRenderers);
        }
        return $uiIr;
    }

    private static function applyAppInnerContainer(array $root, array $appShell): array
    {
        $container = is_array($appShell['innerContainer'] ?? null) ? $appShell['innerContainer'] : [];
        if ($container === []) {
            return $root;
        }

        $attrs = is_array($root['attrs'] ?? null) ? $root['attrs'] : [];
        $attrs['data-openm3-app-container'] = (string)($container['id'] ?? $root['id'] ?? 'app');
        if (($container['label'] ?? '') !== '' && !isset($attrs['aria-label'])) {
            $attrs['aria-label'] = (string)$container['label'];
        }
        $root['attrs'] = $attrs;
        return $root;
    }

    private static function expandUiRenderNode(array $node, array $appShell, array $uiRenderers): array
    {
        $type = (string)($node['type'] ?? '');
        if ($type !== '' && isset($uiRenderers[$type])) {
            return self::renderUiNode($node, $appShell, $uiRenderers[$type]);
        }

        if (is_array($node['children'] ?? null)) {
            foreach ($node['children'] as $index => $child) {
                if (is_array($child)) {
                    $node['children'][$index] = self::expandUiRenderNode($child, $appShell, $uiRenderers);
                }
            }
        }

        return $node;
    }

    private static function renderUiNode(array $node, array $appShell, array $renderer): array
    {
        return match ((string)($renderer['renderer'] ?? '')) {
            'appShell.menu' => self::appMenuNode($node, $appShell, is_array($renderer['shape'] ?? null) ? $renderer['shape'] : []),
            default => throw new RuntimeException('Unsupported UI renderer: ' . (string)($renderer['renderer'] ?? '')),
        };
    }

    private static function appMenuNode(array $node, array $appShell, array $shape): array
    {
        $menu = is_array($appShell['menu'] ?? null) ? $appShell['menu'] : [];
        $items = is_array($menu['items'] ?? null) ? $menu['items'] : [];
        $rootShape = is_array($shape['root'] ?? null) ? $shape['root'] : [];

        return [
            'type' => (string)($rootShape['type'] ?? 'view'),
            'id' => self::appMenuShapeFallback($rootShape['id'] ?? null, $node, $menu, 'app_menu'),
            'layout' => (string)($rootShape['layout'] ?? 'nav'),
            'attrs' => self::appMenuRootAttrs(is_array($rootShape['attrs'] ?? null) ? $rootShape['attrs'] : [], $node, $menu),
            'children' => self::appMenuChildren($items),
        ];
    }

    private static function appMenuRootAttrs(array $attrsShape, array $node, array $menu): array
    {
        $attrs = [];
        foreach ($attrsShape as $name => $definition) {
            $attrs[(string)$name] = self::appMenuShapeFallback($definition, $node, $menu, '');
        }
        if ($attrs === []) {
            $attrs['data-openm3-menu'] = (string)($menu['id'] ?? $node['id'] ?? 'app_menu');
        }
        return $attrs;
    }

    private static function appMenuShapeFallback(mixed $definition, array $node, array $menu, string $default): string
    {
        if (is_array($definition) && is_array($definition['fallback'] ?? null)) {
            foreach ($definition['fallback'] as $candidate) {
                if (!is_string($candidate)) {
                    continue;
                }
                $value = match ($candidate) {
                    'node.id' => $node['id'] ?? null,
                    'source.id' => $menu['id'] ?? null,
                    default => $candidate,
                };
                if (is_string($value) && $value !== '') {
                    return $value;
                }
            }
        }
        if (is_string($definition) && $definition !== '') {
            return $definition;
        }
        return $default;
    }

    private static function appMenuChildren(array $items, string $prefix = 'nav'): array
    {
        $children = [];
        foreach ($items as $item) {
            if (!is_array($item)) {
                continue;
            }
            $node = self::appMenuItemNode($item, $prefix);
            if ($node !== null) {
                $children[] = $node;
            }
        }
        return $children;
    }

    private static function appMenuItemNode(array $item, string $prefix): ?array
    {
        $id = (string)($item['id'] ?? $item['state'] ?? '');
        if ($id === '') {
            return null;
        }

        $childItems = is_array($item['items'] ?? null) ? $item['items'] : (is_array($item['children'] ?? null) ? $item['children'] : []);
        if ($childItems !== []) {
            $group = [
                'type' => 'view',
                'id' => $prefix . '_' . $id,
                'layout' => 'stack',
                'attrs' => [
                    'data-openm3-menu-group' => $id,
                ],
                'children' => [
                    [
                        'type' => 'text',
                        'id' => $prefix . '_' . $id . '_label',
                        'text' => $item['label'] ?? $id,
                    ],
                    [
                        'type' => 'view',
                        'id' => $prefix . '_' . $id . '_items',
                        'layout' => 'stack',
                        'attrs' => [
                            'data-openm3-menu-level' => 'nested',
                        ],
                        'children' => self::appMenuChildren($childItems, $prefix . '_' . $id),
                    ],
                ],
            ];
            foreach (['show', 'if', 'class', 'className', 'style'] as $property) {
                if (array_key_exists($property, $item)) {
                    $group[$property] = $item[$property];
                }
            }
            return $group;
        }

        $state = (string)($item['state'] ?? $id);
        if ($state === '') {
            return null;
        }
        $stateLiteral = json_encode($state, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        $class = is_array($item['class'] ?? null) ? $item['class'] : [];
        $class['is-active'] = 'viewModel.currentPage === ' . $stateLiteral;
        $attrs = is_array($item['attrs'] ?? null) ? $item['attrs'] : [];
        $attrs['aria-current'] = [
            'bind' => 'viewModel.currentPage === ' . $stateLiteral . " ? 'page' : 'false'",
        ];
        $link = [
            'type' => 'link',
            'id' => $prefix . '_' . $id,
            'label' => $item['label'] ?? $state,
            'state' => $state,
            'path' => (string)($item['path'] ?? ('./' . $state)),
            'class' => $class,
            'attrs' => $attrs,
        ];
        foreach (['show', 'if', 'className', 'style'] as $property) {
            if (array_key_exists($property, $item)) {
                $link[$property] = $item[$property];
            }
        }
        return $link;
    }

    private static function applyUiPatches(array $uiIr, string $appRoot, string $target): array
    {
        $patches = self::readUiPatches($appRoot, $target);
        foreach ($patches as $patchFile) {
            foreach ($patchFile['operations'] as $index => $operation) {
                $uiIr['root'] = self::applyUiPatchOperation($uiIr['root'], $operation, $patchFile['source'], $index);
            }
        }
        return [$uiIr, $patches];
    }

    private static function readUiPatches(string $appRoot, string $target): array
    {
        $patchRoot = $appRoot . '/src/ui/main/patches';
        if (!is_dir($patchRoot)) {
            return [];
        }

        $patches = [];
        foreach (self::listFiles($patchRoot) as $path) {
            if (!str_ends_with($path, '.json')) {
                continue;
            }
            $definition = self::readJson($path);
            if (!self::uiPatchMatchesTarget($definition, $target)) {
                continue;
            }
            $operations = $definition['patches'] ?? $definition['operations'] ?? [];
            if (!is_array($operations)) {
                throw new RuntimeException('UI patch operations must be an array: ' . $path);
            }
            $patches[] = [
                'source' => 'src/ui/main/patches/' . self::relativeTo($patchRoot, $path),
                'target' => $definition['target'] ?? $definition['targets'] ?? '*',
                'operations' => $operations,
            ];
        }
        return $patches;
    }

    private static function uiPatchMatchesTarget(array $definition, string $target): bool
    {
        $targets = $definition['targets'] ?? $definition['target'] ?? '*';
        if (!is_array($targets)) {
            $targets = [$targets];
        }
        foreach ($targets as $selector) {
            if (!is_string($selector)) {
                continue;
            }
            if ($selector === '*' || self::selectorMatches($selector, $target)) {
                return true;
            }
        }
        return false;
    }

    private static function applyUiPatchOperation(mixed $root, array $operation, string $source, int $index): mixed
    {
        if (!is_array($root)) {
            throw new RuntimeException("UI patch {$source}#{$index} cannot patch an empty root.");
        }

        $op = strtolower((string)($operation['op'] ?? $operation['operation'] ?? ''));
        $id = self::uiPatchTargetId($operation);
        if ($op === '' || $id === '') {
            throw new RuntimeException("UI patch {$source}#{$index} requires op and target id.");
        }

        $applied = false;
        $root = self::patchUiNode($root, $id, $op, $operation, $applied);
        if (!$applied) {
            throw new RuntimeException("UI patch {$source}#{$index} did not match id {$id}.");
        }
        return $root;
    }

    private static function uiPatchTargetId(array $operation): string
    {
        $target = $operation['target'] ?? $operation['select'] ?? [];
        if (is_string($target)) {
            return $target;
        }
        if (is_array($target)) {
            return (string)($target['id'] ?? '');
        }
        return (string)($operation['id'] ?? '');
    }

    private static function patchUiNode(mixed $node, string $id, string $op, array $operation, bool &$applied): mixed
    {
        if (!is_array($node)) {
            return $node;
        }

        if (($node['id'] ?? null) === $id) {
            $applied = true;
            return self::patchMatchedUiNode($node, $op, $operation, $id);
        }

        if (is_array($node['children'] ?? null)) {
            $children = [];
            foreach ($node['children'] as $child) {
                $patched = self::patchUiNode($child, $id, $op, $operation, $applied);
                if ($patched !== null) {
                    $children[] = $patched;
                }
            }
            $node['children'] = $children;
        }
        return $node;
    }

    private static function patchMatchedUiNode(array $node, string $op, array $operation, string $id): ?array
    {
        return match ($op) {
            'append' => self::appendUiPatchContent($node, $operation),
            'prepend' => self::prependUiPatchContent($node, $operation),
            'replace' => self::uiPatchContent($operation),
            'remove' => null,
            'merge' => self::mergeUiPatchContent($node, $operation),
            default => throw new RuntimeException("Unsupported UI patch operation {$op} for id {$id}."),
        };
    }

    private static function appendUiPatchContent(array $node, array $operation): array
    {
        $children = is_array($node['children'] ?? null) ? $node['children'] : [];
        $children = array_merge($children, self::uiPatchContentList($operation));
        $node['children'] = $children;
        return $node;
    }

    private static function prependUiPatchContent(array $node, array $operation): array
    {
        $children = is_array($node['children'] ?? null) ? $node['children'] : [];
        $children = array_merge(self::uiPatchContentList($operation), $children);
        $node['children'] = $children;
        return $node;
    }

    private static function mergeUiPatchContent(array $node, array $operation): array
    {
        $content = self::uiPatchContent($operation);
        return array_replace_recursive($node, $content);
    }

    private static function uiPatchContent(array $operation): array
    {
        $content = $operation['node'] ?? $operation['content'] ?? null;
        if (!is_array($content)) {
            throw new RuntimeException('UI patch content must be an object.');
        }
        return $content;
    }

    private static function uiPatchContentList(array $operation): array
    {
        if (isset($operation['nodes'])) {
            if (!is_array($operation['nodes'])) {
                throw new RuntimeException('UI patch nodes must be an array.');
            }
            return $operation['nodes'];
        }
        return [self::uiPatchContent($operation)];
    }

    private static function uiPageStateId(mixed $node): ?string
    {
        if (!is_array($node) || ($node['type'] ?? null) !== 'view') {
            return null;
        }
        $show = $node['show'] ?? null;
        if (!is_string($show)) {
            return null;
        }
        if (preg_match('/^\s*viewModel\.currentPage\s*===\s*[\'\"]([A-Za-z0-9_-]+)[\'\"]\s*$/', $show, $matches) !== 1) {
            return null;
        }
        return $matches[1];
    }

    private static function materializeUiPageTemplates(string $buildRoot, array $pageTemplates): array
    {
        if ($pageTemplates === []) {
            return [];
        }

        $written = [];
        foreach ($pageTemplates as $stateId => $template) {
            self::requiredIdentifier($stateId, 'UI page template');
            $relative = 'app/ui/main/pages/' . $stateId . '.template.js';
            $module = [
                'kind' => 'openm3-ui-page-template',
                'version' => 1,
                'state' => $stateId,
                'root' => $template['root'],
            ];
            $outputPath = $buildRoot . '/' . $relative;
            self::ensureDir(dirname($outputPath));
            file_put_contents($outputPath, 'export default ' . rtrim(self::json($module)) . ";\n");
            $written[] = $relative;
        }
        return $written;
    }

    private static function materializeProcesses(string $buildRoot, array $manifest): array
    {
        $written = [];
        $appJsonRelative = 'app/processes/process.manifest.json';
        self::ensureDir(dirname($buildRoot . '/' . $appJsonRelative));
        file_put_contents($buildRoot . '/' . $appJsonRelative, self::json($manifest));
        $written[] = $appJsonRelative;

        $appJsRelative = 'app/processes/process.manifest.js';
        file_put_contents($buildRoot . '/' . $appJsRelative, 'export default ' . rtrim(self::json($manifest)) . ";\n");
        $written[] = $appJsRelative;

        $backendJsonRelative = 'backend/processes/process.manifest.json';
        self::ensureDir(dirname($buildRoot . '/' . $backendJsonRelative));
        file_put_contents($buildRoot . '/' . $backendJsonRelative, self::json($manifest));
        $written[] = $backendJsonRelative;

        return $written;
    }

    private static function materializeDescriptiveJsRuntime(string $repoRoot, string $buildRoot): array
    {
        $sourceRoot = self::resolveDescriptiveJsCoreRoot($repoRoot);
        $targetRoot = $buildRoot . '/app/runtime/descriptivejs/core';
        self::ensureDir($targetRoot);

        $written = [];
        foreach (self::listFiles($sourceRoot) as $sourcePath) {
            if (!str_ends_with($sourcePath, '.js')) {
                continue;
            }
            $relative = self::relativeTo($sourceRoot, $sourcePath);
            $targetPath = $targetRoot . '/' . $relative;
            self::ensureDir(dirname($targetPath));
            $content = file_get_contents($sourcePath);
            if ($content === false) {
                throw new RuntimeException('Failed to read DescriptiveJS runtime file: ' . $sourcePath);
            }
            if ($relative === 'main.js') {
                $content = self::stripDescriptiveJsDemoBoot($content);
            }
            file_put_contents($targetPath, $content);
            $written[] = 'app/runtime/descriptivejs/core/' . $relative;
        }

        sort($written);
        return $written;
    }

    private static function resolveDescriptiveJsCoreRoot(string $repoRoot): string
    {
        $candidates = [];
        $envRoot = getenv('OPENM3_DESCRIPTIVEJS_ROOT');
        if (is_string($envRoot) && $envRoot !== '') {
            $candidates[] = self::normalizeSlashes($envRoot);
            $candidates[] = self::normalizeSlashes($envRoot . '/src/core');
        }
        $candidates[] = $repoRoot . '/deps/descriptivejs/src/core';
        $candidates[] = $repoRoot . '/vendor/descriptivejs/src/core';
        $candidates[] = dirname($repoRoot) . '/open_m3_primary/_legacy_code/descriptivejs/src/core';
        $candidates[] = '/home/alexv/__AI/open_m3/open_m3_primary/_legacy_code/descriptivejs/src/core';

        foreach ($candidates as $candidate) {
            if (is_dir($candidate) && is_file($candidate . '/dnode.js') && is_file($candidate . '/main.js')) {
                return $candidate;
            }
        }

        throw new RuntimeException('Unable to locate DescriptiveJS src/core. Set OPENM3_DESCRIPTIVEJS_ROOT to the DescriptiveJS checkout.');
    }

    private static function stripDescriptiveJsDemoBoot(string $content): string
    {
        $start = strpos($content, '// TEST ONLY');
        $end = strpos($content, "\nexport const DLib", $start === false ? 0 : $start);
        if ($start === false || $end === false || $end <= $start) {
            return $content;
        }

        return substr($content, 0, $start)
            . '// DescriptiveJS demo process boot removed by Open M3 materialization.' . PHP_EOL
            . substr($content, $end + 1);
    }


    private static function materializeUiStateEntrypoints(string $buildRoot, array $uiIr): array
    {
        $states = $uiIr['uiStates'] ?? [];
        if (!is_array($states) || $states === []) {
            return [];
        }
        $indexPath = $buildRoot . '/app/index.html';
        if (!is_file($indexPath)) {
            return [];
        }
        $indexHtml = file_get_contents($indexPath);
        if ($indexHtml === false) {
            throw new RuntimeException('Failed to read generated app index for UI state entrypoints.');
        }

        $written = [];
        foreach ($states as $stateId => $state) {
            if (!is_array($state)) {
                continue;
            }
            $path = trim((string)($state['path'] ?? $stateId), '/');
            if ($path === '' || str_contains($path, ':') || str_contains($path, '*')) {
                continue;
            }
            $relativePath = self::normalizeRelativePath($path);
            if ($relativePath === '' || str_starts_with($relativePath, 'api/')) {
                continue;
            }
            $depth = count(explode('/', $relativePath));
            $baseHref = str_repeat('../', $depth);
            $entryHtml = preg_replace('/<head>\s*/', "<head>\n  <base href=\"{$baseHref}\">\n", $indexHtml, 1) ?? $indexHtml;
            $outputRelative = 'app/' . $relativePath . '/index.html';
            $outputPath = $buildRoot . '/' . $outputRelative;
            self::ensureDir(dirname($outputPath));
            file_put_contents($outputPath, $entryHtml);
            $written[] = $outputRelative;
        }
        return $written;
    }

    private static function materializeBackendModels(string $buildRoot, array $models): array
    {
        if (!$models) {
            return [];
        }

        $written = [];
        $manifest = [
            'kind' => 'open-m3-backend-models',
            'version' => 1,
            'adapter' => 'omi-frame',
            'dataClass' => null,
            'models' => [],
            'limits' => [
                'openM3ModelRicherThanOmiFrame' => true,
                'strategy' => 'Only class-level Omi Frame model properties are emitted. Nested Open M3 property model mutations are intentionally not mapped to Omi Frame.',
            ],
        ];

        $namespace = self::namespaceName((string)($models[0]['namespace'] ?? 'Omi\\OpenM3'));
        $manifest['dataClass'] = $namespace . '\\App';

        foreach ($models as $model) {
            $modelName = self::modelName($model);
            $outputRelative = 'backend/omi-frame/code_inst/model/' . $modelName . '.class.php';
            $outputPath = $buildRoot . '/' . $outputRelative;
            self::ensureDir(dirname($outputPath));
            file_put_contents($outputPath, self::renderOmiFrameModel($model));
            $written[] = $outputRelative;
            $properties = $model['properties'] ?? [];
            $scalarProperties = [];
            $semanticProperties = [];
            foreach ($properties as $propertyName => $property) {
                if (!is_array($property)) {
                    continue;
                }
                $propertyName = (string)$propertyName;
                $semanticProperties[] = [
                    'name' => $propertyName,
                    'type' => self::openM3PropertyType($property),
                    'list' => self::openM3PropertyIsList($property),
                    'struct' => self::openM3PropertyStructKind($property),
                    'required' => (bool)($property['required'] ?? false),
                    'storage' => $property['storage'] ?? null,
                ];
                if (self::openM3PropertyIsScalar($property)) {
                    $scalarProperties[] = $propertyName;
                }
            }
            $manifest['models'][] = [
                'model' => $modelName,
                'source' => $model['source'] ?? null,
                'output' => $outputRelative,
                'namespace' => $model['namespace'] ?? null,
                'storageTable' => $model['storage']['table'] ?? null,
                'appProperty' => self::omiAppPropertyName($model),
                'properties' => array_values(array_unique(array_merge(['Id'], $scalarProperties))),
                'semanticProperties' => $semanticProperties,
            ];
        }

        $appRelative = 'backend/omi-frame/code_inst/model/App.class.php';
        file_put_contents($buildRoot . '/' . $appRelative, self::renderOmiFrameAppModel($models, $namespace));
        $written[] = $appRelative;

        $adapterRelative = 'backend/omi-frame/openm3_omi_adapter.php';
        file_put_contents($buildRoot . '/' . $adapterRelative, self::renderOmiFrameAdapter($manifest));
        $written[] = $adapterRelative;


        foreach (self::renderOmiFrameProvisionFiles($manifest) as $relativePath => $contents) {
            $outputPath = $buildRoot . '/' . $relativePath;
            self::ensureDir(dirname($outputPath));
            file_put_contents($outputPath, $contents);
            $written[] = $relativePath;
        }

        $manifestRelative = 'backend/omi-frame/models.manifest.json';
        file_put_contents($buildRoot . '/' . $manifestRelative, self::json($manifest));
        $written[] = $manifestRelative;
        return $written;
    }

    private static function renderOmiFrameAppModel(array $models, string $namespace): string
    {
        $lines = [
            '<?php',
            '',
            'namespace ' . $namespace . ';',
            '',
            '/**',
            ' * Generated Open M3 data class for the Omi Frame adapter.',
            ' *',
            ' * @storage.table $App',
            ' * @class.name App',
            ' */',
            'abstract class App_openm3_model_ extends \\QModel',
            '{',
            "\tpublic static $" . 'FromAlias;',
            "\tpublic static $" . '_USE_SECURITY_FILTERS = false;',
            "\tpublic static $" . '_USE_FILTER_BY_OWNERSHIP = false;',
            "\tpublic static $" . '_USE_SEPARATE_INSTANCES = false;',
            "\tpublic static $" . '_SYNC_ITEMS_ON_PROCESS = false;',
            '',
        ];

        foreach ($models as $model) {
            $modelName = self::modelName($model);
            $appProperty = self::omiAppPropertyName($model);
            $lines[] = "\t/**";
            $lines[] = "\t * @var {$modelName}[]";
            $lines[] = "\t */";
            $lines[] = "\tprotected $" . $appProperty . ';';
            $lines[] = '';
        }

        $lines[] = "\tpublic static function Before_API_Query($" . "from, $" . "selector = null, $" . "parameters = null, $" . "only_first = false, $" . "id = null)";
        $lines[] = "\t{";
        $lines[] = "\t\treturn [false, null];";
        $lines[] = "\t}";
        $lines[] = '';
        foreach (['GetFormBinds', 'GetListBinds'] as $methodName) {
            $lines[] = "\tpublic static function {$methodName}($" . "from)";
            $lines[] = "\t{";
            $lines[] = "\t\treturn [];";
            $lines[] = "\t}";
            $lines[] = '';
        }

        foreach (['GetFormEntity_Final', 'GetListEntity_Final', 'GetEntityForGenerateForm_Final', 'GetEntityForGenerateList_Final'] as $methodName) {
            $lines[] = "\tpublic static function {$methodName}($" . "from)";
            $lines[] = "\t{";
            $lines[] = "\t\treturn null;";
            $lines[] = "\t}";
            $lines[] = '';
        }

        $lines[] = '}';
        return implode("\n", $lines) . "\n";
    }

    private static function omiAppPropertyName(array $model): string
    {
        return self::requiredIdentifier($model['appProperty'] ?? $model['storage']['table'] ?? (self::modelName($model) . 's'), 'appProperty');
    }

    private static function openM3OmiCrudConfig(array $manifest): array
    {
        $resources = [];
        foreach (($manifest['models'] ?? []) as $model) {
            if (!is_array($model)) {
                continue;
            }

            $modelName = self::requiredIdentifier($model['model'] ?? null, 'crud.model');
            $appProperty = self::requiredIdentifier($model['appProperty'] ?? ($modelName . 's'), "{$modelName}.appProperty");
            $namespace = self::namespaceName((string)($model['namespace'] ?? 'Omi\\OpenM3'));
            $collection = self::apiPropertyName($appProperty);
            $singular = self::apiPropertyName($modelName);
            $properties = array_values(array_unique($model['properties'] ?? ['Id']));
            $selector = implode(',', $properties);
            $fields = [];
            foreach (($model['semanticProperties'] ?? []) as $property) {
                if (!is_array($property) || ($property['struct'] ?? null) !== null || ($property['list'] ?? false)) {
                    continue;
                }
                $propertyName = self::requiredIdentifier($property['name'] ?? null, "{$modelName}.property");
                $fields[] = [
                    'property' => $propertyName,
                    'api' => self::apiPropertyName($propertyName),
                    'type' => (string)($property['type'] ?? 'string'),
                    'required' => (bool)($property['required'] ?? false),
                ];
            }
            if (!in_array('Id', array_column($fields, 'property'), true)) {
                array_unshift($fields, [
                    'property' => 'Id',
                    'api' => 'id',
                    'type' => 'integer',
                    'required' => false,
                ]);
            }

            $resources[$modelName] = [
                'name' => $modelName,
                'model' => $modelName,
                'class' => $namespace . '\\' . $modelName,
                'collection' => $collection,
                'singular' => $singular,
                'omiCollection' => $appProperty,
                'selector' => $selector,
                'fields' => $fields,
                'routes' => [
                    'db/' . $collection,
                    'db/' . $collection . '/{id}',
                    'db/' . $singular,
                    'db/' . $singular . '/{id}',
                ],
                'cascadeDelete' => [],
            ];
        }

        foreach (($manifest['models'] ?? []) as $model) {
            if (!is_array($model)) {
                continue;
            }
            $modelName = (string)($model['model'] ?? '');
            if ($modelName === '' || !isset($resources[$modelName])) {
                continue;
            }
            foreach (($model['semanticProperties'] ?? []) as $property) {
                if (!is_array($property) || ($property['struct'] ?? null) !== 'sub' || ($property['list'] ?? false) !== true) {
                    continue;
                }
                $targetModel = (string)($property['type'] ?? '');
                $foreignKey = (string)($property['storage']['oneToMany'] ?? '');
                if ($targetModel !== '' && $foreignKey !== '' && isset($resources[$targetModel])) {
                    $resources[$modelName]['cascadeDelete'][] = [
                        'resource' => $resources[$targetModel]['collection'],
                        'foreignKey' => $foreignKey,
                    ];
                }
            }
        }

        return [
            'kind' => 'open-m3-omi-crud-config',
            'version' => 1,
            'page' => [
                'defaultLimit' => 10,
                'maxLimit' => 50,
            ],
            'resources' => array_values($resources),
        ];
    }

    private static function renderOmiFrameAdapter(array $manifest): string
    {
        $manifestPhp = var_export($manifest, true);
        $crudConfigPhp = var_export(self::openM3OmiCrudConfig($manifest), true);
        $adapter = <<<'PHP'
<?php

declare(strict_types=1);

function openm3_omi_manifest(): array
{
    return __OPENM3_OMI_MANIFEST__;
}

function openm3_omi_fail(string $message, array $context = []): never
{
    throw new RuntimeException($message . ($context ? ' :: ' . json_encode($context, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) : ''));
}

function openm3_omi_crud_config(): array
{
    return __OPENM3_OMI_CRUD_CONFIG__;
}

function openm3_omi_boot(bool $syncSchema = false): void
{
    static $booted = false;
    if ($booted && !$syncSchema) {
        return;
    }

    if ($syncSchema) {
        $_GET['force_resync'] = $_GET['force_resync'] ?? '1';
        $_GET['force_dbsync'] = $_GET['force_dbsync'] ?? '1';
    }

    require_once __DIR__ . '/init.php';
    require_once OPENM3_OMI_FRAME_ROOT . '/src/openm3/OpenM3OmiCrudRuntime.php';

    $booted = true;
}

function openm3_omi_schema_sync(): array
{
    openm3_omi_boot(true);
    return ['ok' => true, 'adapter' => 'omi-frame', 'schema' => 'synced-by-orm'];
}

function openm3_omi_crud_runtime(): OpenM3OmiCrudRuntime
{
    openm3_omi_boot(false);
    return new OpenM3OmiCrudRuntime(openm3_omi_crud_config());
}
PHP;
        return str_replace(
            ['__OPENM3_OMI_MANIFEST__', '__OPENM3_OMI_CRUD_CONFIG__'],
            [$manifestPhp, $crudConfigPhp],
            $adapter
        );
    }

    private static function renderOmiFrameProvisionFiles(array $manifest): array
    {
        $dataClass = self::phpString($manifest['dataClass']);
        $omiRootDefault = self::phpString('../../../../../../../deps/omi-frame');
        $dbDefault = self::phpString('openm3_invoice_project');
        $config = <<<PHP
<?php

declare(strict_types=1);

function openm3_env(string \$name, string \$default = ''): string
{
    \$value = getenv(\$name);
    if (\$value !== false && \$value !== '') {
        return (string)\$value;
    }
    if (isset(\$_SERVER[\$name]) && \$_SERVER[\$name] !== '') {
        return (string)\$_SERVER[\$name];
    }
    return \$default;
}

function openm3_resolve_path(string \$baseDir, string \$path): string
{
    \$path = rtrim(\$path, '/');
    if (\$path === '') {
        return '';
    }
    if (\$path[0] === '/') {
        return \$path;
    }
    \$resolved = realpath(\$baseDir . '/' . \$path);
    return \$resolved === false ? \$baseDir . '/' . \$path : \$resolved;
}

function openm3_require_php_runtime(): void
{
    if (PHP_VERSION_ID < 80300) {
        throw new RuntimeException('Open M3 Omi runtime requires PHP 8.3 or newer; current runtime is ' . PHP_VERSION . '.');
    }
    \$requiredExtensions = [
        'ctype',
        'date',
        'json',
        'mbstring',
        'mysqli',
        'pcre',
        'reflection',
        'spl',
        'tokenizer',
    ];
    \$missing = [];
    foreach (\$requiredExtensions as \$extension) {
        if (!extension_loaded(\$extension)) {
            \$missing[] = \$extension;
        }
    }
    if (\$missing !== []) {
        throw new RuntimeException('Open M3 Omi runtime is missing required PHP extension(s): ' . implode(', ', \$missing) . '.');
    }
}

openm3_require_php_runtime();

\$omiRoot = openm3_resolve_path(__DIR__, openm3_env('OPENM3_OMI_FRAME_ROOT', {$omiRootDefault}));
if (\$omiRoot === '' || !is_file(\$omiRoot . '/src/init.php')) {
    throw new RuntimeException('Set OPENM3_OMI_FRAME_ROOT to a readable Omi Frame checkout/runtime.');
}

define('OPENM3_OMI_FRAME_ROOT', \$omiRoot);

define('OMI_ORM_ONLY', true);
define('Q_USE_XSS_INPUT_PROTECTION', false);
define('Q_IS_TFUSE', true);
define('dev_ip', '127.0.0.1');
define('dev_email', 'openm3@example.local');
define('Q_MYSQL_TIMEZONE', date_default_timezone_get());
define('Q_RUNNING_PATH', __DIR__ . '/');
define('BASE_HREF', '/');

if (!defined('Q_GENERATED_VIEW_FOLDER_TAG')) {
    define('Q_GENERATED_VIEW_FOLDER_TAG', '');
}
define('Q_SHOW_LAYOUT_BOXES', false);
define('Q_VIEW_RES', OPENM3_OMI_FRAME_ROOT . '/common-app/view/res/');
define('Q_VIEW_IMG_RESPONSIVE', OPENM3_OMI_FRAME_ROOT . '/common-app/view/img.responsive/');
define('Q_Gen_Namespace', 'Omi\\OpenM3\\View');
define('Q_GENERATED_VIEW_FOLDER', '~includes/generated-ui/');
define('QGEN_SaveDirBase', Q_GENERATED_VIEW_FOLDER);
define('Q_DATA_CLASS', {$dataClass});
define('Q_GENERATE_GRID_BOXES_BY_DEFAULT', true);
define('Q_MODEL_SUBPART_IS_DEFAULT', true);
define('Q_RUN_CODE_UPGRADE_TO_TRAIT', false);
define('Q_RUN_CODE_NEW_AS_TRAITS', true);
define('QGEN_Templates_Path', OPENM3_OMI_FRAME_ROOT . '/common/gens/templates/');
define('QGEN_ConfigDirBase', '~backend_config/');
define('Q_DEFAULT_ENCRYPT_KEY', 'openm3-generated-omi-adapter');
define('POSTCODE_USE_SYSTEM', openm3_env('OPENM3_POSTCODE_USE_SYSTEM', 'google-maps'));
define('APP_OWNER_COUNTRY_CODE', openm3_env('OPENM3_APP_OWNER_COUNTRY_CODE', 'RO'));

define('MyProject_MysqlUser', openm3_env('OPENM3_DB_USER', openm3_env('USER', '')));
define('MyProject_MysqlPass', openm3_env('OPENM3_DB_PASSWORD', ''));
define('MyProject_MysqlDb', openm3_env('OPENM3_DB_NAME', {$dbDefault}));
define('MyProject_MysqlHost', openm3_env('OPENM3_DB_HOST', 'localhost'));
define('MyProject_Mysql_Socket', openm3_env('OPENM3_DB_SOCKET', '/run/mysqld/mysqld.sock'));

\$_SERVER['REQUEST_URI'] = \$_SERVER['REQUEST_URI'] ?? '/';
define('Q_REMOTE_ADDR', \$_SERVER['REMOTE_ADDR'] ?? '127.0.0.1');
PHP;

        $init = <<<'PHP'
<?php

declare(strict_types=1);

chdir(__DIR__);
require_once __DIR__ . '/config.php';
require_once OPENM3_OMI_FRAME_ROOT . '/src/init.php';

error_reporting(E_ALL & ~(E_NOTICE | E_WARNING | E_DEPRECATED));

\QAutoload::LoadModule('code_inst/classes/', false, 'openm3', 'openm3');
\QAutoload::LoadModule('code_inst/model/', false, 'openm3_model', 'openm3');
\QAutoload::AddMainFolder('code/', 'code', 'code');

require_once 'code/_security.php';

function openm3_omi_exception_payload(Throwable $exception): array
{
    return [
        'class' => get_class($exception),
        'message' => $exception->getMessage(),
        'file' => $exception->getFile(),
        'line' => $exception->getLine(),
        'trace' => $exception->getTraceAsString(),
    ];
}

function openm3_omi_sync_diagnostics(string $phase, string $output, ?Throwable $exception = null): bool
{
    $logsDir = __DIR__ . '/logs';
    if (!is_dir($logsDir)) {
        mkdir($logsDir, 0775, true);
    }
    if ($output !== '') {
        file_put_contents($logsDir . '/openm3-sync-output.html', $output);
    }

    $lastScanException = (class_exists('\\QAutoload') && method_exists('\\QAutoload', 'GetLastScanForChangesException'))
        ? \QAutoload::GetLastScanForChangesException()
        : null;
    $lastCodeSync2Exception = (class_exists('\\QCodeSync2') && method_exists('\\QCodeSync2', 'GetLastException'))
        ? \QCodeSync2::GetLastException()
        : null;

    if ($exception || $lastScanException || $lastCodeSync2Exception) {
        file_put_contents($logsDir . '/openm3-sync-error.json', json_encode([
            'ok' => false,
            'phase' => $phase,
            'time' => date(DATE_ATOM),
            'exception' => $exception ? openm3_omi_exception_payload($exception) : null,
            'lastScanForChangesException' => $lastScanException ? openm3_omi_exception_payload($lastScanException) : null,
            'lastCodeSync2Exception' => $lastCodeSync2Exception ? openm3_omi_exception_payload($lastCodeSync2Exception) : null,
        ], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES));
        return true;
    }

    return false;
}

function openm3_omi_run_sync(string $phase, callable $callback): string
{
    $returnedOutput = '';
    $exception = null;
    ob_start();
    try {
        $returnedOutput = (string)$callback();
    } catch (Throwable $caught) {
        $exception = $caught;
    }
    $bufferedOutput = (string)ob_get_clean();
    $output = $bufferedOutput . $returnedOutput;
    $hasSyncError = openm3_omi_sync_diagnostics($phase, $output, $exception);
    if ($exception) {
        throw $exception;
    }
    if ($hasSyncError) {
        throw new RuntimeException('Open M3 Omi sync reported an internal ScanForChanges/QCodeSync2 error. See logs/openm3-sync-error.json.');
    }
    return $output;
}

$GLOBALS['OPENM3_OMI_SYNC_OUTPUT'] = '';
if ($_GET['force_resync'] ?? false) {
    $GLOBALS['OPENM3_OMI_SYNC_OUTPUT'] = openm3_omi_run_sync('force_resync', static fn(): string => (string)\QAutoload::EnableDevelopmentMode(true, true, true));
} else {
    $GLOBALS['OPENM3_OMI_SYNC_OUTPUT'] = openm3_omi_run_sync('development_mode', static fn(): string => (string)\QAutoload::EnableDevelopmentMode(true));
}

if (MyProject_MysqlUser === '') {
    throw new RuntimeException('OPENM3_DB_USER is required for Omi Frame storage boot.');
}

$mysql = new \QMySqlStorage(
    'sql',
    MyProject_MysqlHost,
    MyProject_MysqlUser,
    MyProject_MysqlPass,
    MyProject_MysqlDb,
    (int)ini_get('mysqli.default_port'),
    MyProject_Mysql_Socket
);
$mysql->connect();
$mysql->connection->query('SET NAMES utf8mb4');
$mysql->connection->query("SET SESSION sql_mode = CONCAT(@@sql_mode, ',NO_UNSIGNED_SUBTRACTION')");
\QApp::SetStorage($mysql);
$tz = (new DateTime('now', new DateTimeZone(Q_MYSQL_TIMEZONE)))->format('P');
\QApp::GetStorage()->connection->query("SET time_zone='{$tz}';");
\QModel::SetDefaultLanguage_Dim('en');
\QModel::SetLanguage_Dim('en');

if ($_GET['force_dbsync'] ?? false) {
    \QApp::SetDataClass(Q_DATA_CLASS, true, true);
} else {
    \QApp::SetDataClass(Q_DATA_CLASS);
    include 'sync_lang.php';
}

\QApp::EnableLegacyErrorHandling(false);
PHP;

        $index = <<<'PHP'
<?php

declare(strict_types=1);

require_once __DIR__ . '/init.php';

if ($_GET['force_resync'] ?? false) {
    header('Content-Type: text/html; charset=utf-8');
    $syncOutput = (string)($GLOBALS['OPENM3_OMI_SYNC_OUTPUT'] ?? '');
    if ($syncOutput !== '') {
        echo $syncOutput;
        if (!str_ends_with($syncOutput, PHP_EOL)) {
            echo PHP_EOL;
        }
    }

    $_Q_FRAME_LOAD_ARRAY = null;
    $autoloadPath = __DIR__ . '/code/temp/autoload.php';
    if (is_file($autoloadPath)) {
        require $autoloadPath;
    }
    if (!is_array($_Q_FRAME_LOAD_ARRAY) || count($_Q_FRAME_LOAD_ARRAY) === 0) {
        http_response_code(500);
        echo "OPENM3 OMI RESYNC ERROR: code/temp/autoload.php was not populated." . PHP_EOL;
        exit;
    }

    echo "FINISHED!!!";
    exit;
}

if ($_GET['force_dbsync'] ?? false) {
    header('Content-Type: text/plain; charset=utf-8');
    echo 'DB Sync ready';
    exit;
}

header('Content-Type: application/json; charset=utf-8');
echo json_encode([
    'ok' => true,
    'adapter' => 'omi-frame',
    'dataClass' => Q_DATA_CLASS,
    'developmentMode' => \QAutoload::GetDevelopmentMode(),
], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . PHP_EOL;
PHP;

        $userShim = <<<'PHP'
<?php

namespace Omi;

class User
{
    public static function GetCurrentUser($force = false, $load_if_null = true)
    {
        return null;
    }

    public static function GetSecurityCurrentUser()
    {
        return null;
    }
}
PHP;

        $htaccess = <<<'HTACCESS'
<IfModule mod_rewrite.c>
  RewriteEngine On
  RewriteRule ^api/?$ index.php [QSA,L]
  RewriteRule ^api/(.*)$ index.php?openm3_route=$1 [QSA,L]
</IfModule>
HTACCESS;

        return [
            'backend/omi-frame/config.php' => $config,
            'backend/omi-frame/init.php' => $init,
            'backend/omi-frame/index.php' => $index,
            'backend/omi-frame/.htaccess' => $htaccess,
            'backend/omi-frame/code/_security.php' => "<?php\n// Generated Open M3 Omi runtime security shim.\n",
            'backend/omi-frame/code_inst/classes/User.php' => $userShim,
            'backend/omi-frame/sync_lang.php' => "<?php\n// Generated Open M3 Omi runtime language sync shim.\n",
            'backend/omi-frame/code/temp/autoload.php' => "<?php \$_Q_FRAME_LOAD_ARRAY = [];\n",
            'backend/omi-frame/code/temp/extended_by.php' => "<?php \$_Q_FRAME_EXTENDED_BY = [];\n",
            'backend/omi-frame/code_inst/classes/.openm3-keep' => "",
            'backend/omi-frame/code_inst/view/.openm3-keep' => "",
            'backend/omi-frame/~backend_config/.openm3-keep' => "",
            'backend/omi-frame/~includes/generated-ui/.openm3-keep' => "",
            'backend/omi-frame/logs/.openm3-keep' => "",
        ];
    }

    private static function renderOmiFrameModel(array $model): string
    {
        $modelName = self::modelName($model);
        $namespace = self::namespaceName((string)($model['namespace'] ?? 'Omi\\OpenM3'));
        $storageTable = self::requiredIdentifier($model['storage']['table'] ?? null, 'storage.table');
        $captionProperties = $model['captionProperties'] ?? ['Id'];
        if (!is_array($captionProperties) || $captionProperties === []) {
            throw new RuntimeException("Model {$modelName} captionProperties must be a non-empty array.");
        }
        foreach ($captionProperties as $property) {
            self::requiredIdentifier($property, "{$modelName}.captionProperties");
        }

        $properties = $model['properties'] ?? [];
        if (!is_array($properties)) {
            throw new RuntimeException("Model {$modelName} properties must be an object.");
        }
        if (!isset($properties['Id'])) {
            $properties = ['Id' => ['type' => 'integer']] + $properties;
        }

        $className = $modelName . '_openm3_model_';
        $lines = [
            '<?php',
            '',
            'namespace ' . $namespace . ';',
            '',
            '/**',
            ' * Generated from ' . ($model['source'] ?? 'Open M3 model description') . '.',
            ' *',
            ' * @storage.table ' . $storageTable,
            ' * @model.captionProperties ' . implode(',', $captionProperties),
            ' * @class.name ' . $modelName,
            ' */',
            'abstract class ' . $className . ' extends \\QModel',
            '{',
        ];

        foreach ($properties as $propertyName => $property) {
            $propertyName = self::requiredIdentifier($propertyName, "{$modelName}.property");
            if (!is_array($property)) {
                throw new RuntimeException("Model {$modelName}.{$propertyName} must be an object.");
            }
            if (!self::openM3PropertyIsScalar($property)) {
                continue;
            }
            $propertyType = self::openM3PropertyType($property);
            $lines[] = "\t/**";
            $lines[] = "\t * @var " . self::omiPhpDocType($propertyType, (bool)($property['nullable'] ?? false));
            if (($property['required'] ?? false) === true) {
                $lines[] = "\t * @required true";
            }
            if ($storageType = self::omiStorageType($propertyType)) {
                $lines[] = "\t * @storage.type " . $storageType;
            }
            $lines[] = "\t */";
            $lines[] = "\tprotected $" . $propertyName . ';';
            $lines[] = '';
        }

        $lines[] = '}';
        return implode("\n", $lines) . "\n";
    }

    private static function modelName(array $model): string
    {
        return self::requiredIdentifier($model['name'] ?? $model['model'] ?? null, 'model.name');
    }

    private static function openM3PropertyType(array $property): string
    {
        $type = $property['type.name'] ?? $property['type'] ?? 'string';
        if (is_array($type)) {
            $type = $type['name'] ?? 'string';
        }
        if (!is_string($type) || $type === '') {
            throw new RuntimeException('Open M3 property type must be a non-empty string.');
        }
        return $type;
    }

    private static function openM3PropertyIsList(array $property): bool
    {
        if (isset($property['type.list'])) {
            return (bool)$property['type.list'];
        }
        if (isset($property['type']) && is_array($property['type']) && isset($property['type']['list'])) {
            return (bool)$property['type']['list'];
        }
        return false;
    }

    private static function openM3PropertyStructKind(array $property): ?string
    {
        if (array_key_exists('struct.ref', $property)) {
            return 'ref';
        }
        if (($property['struct.weakref'] ?? false) === true) {
            return 'weakref';
        }
        if (($property['struct.sub'] ?? false) === true) {
            return 'sub';
        }
        return null;
    }

    private static function openM3PropertyIsScalar(array $property): bool
    {
        if (self::openM3PropertyStructKind($property) !== null || self::openM3PropertyIsList($property)) {
            return false;
        }
        return self::omiStorageType(self::openM3PropertyType($property)) !== null;
    }

    private static function omiStorageType(string $type): ?string
    {
        return match (strtolower($type)) {
            'string' => 'VARCHAR(255)',
            'text' => 'TEXT',
            'integer', 'int' => 'INT',
            'float', 'double' => 'DECIMAL(20,4)',
            'decimal' => 'DECIMAL(20,4)',
            'boolean', 'bool' => 'TINYINT(1)',
            'date' => 'DATE',
            'datetime', 'timestamp' => 'DATETIME',
            'time' => 'TIME',
            default => null,
        };
    }

    private static function omiPhpDocType(string $type, bool $nullable): string
    {
        $map = [
            'string' => 'string',
            'text' => 'string',
            'integer' => 'integer',
            'int' => 'integer',
            'float' => 'float',
            'double' => 'float',
            'decimal' => 'float',
            'boolean' => 'boolean',
            'bool' => 'boolean',
            'date' => 'date',
            'datetime' => 'datetime',
            'timestamp' => 'timestamp',
            'time' => 'time',
            'mixed' => 'mixed',
        ];
        $mapped = $map[strtolower($type)] ?? $type;
        return $nullable ? '?' . $mapped : $mapped;
    }

    private static function requiredIdentifier(mixed $value, string $label): string
    {
        if (!is_string($value) || !preg_match('/^[A-Za-z_][A-Za-z0-9_]*$/', $value)) {
            throw new RuntimeException("Invalid identifier for {$label}.");
        }
        return $value;
    }

    private static function requiredDottedName(mixed $value, string $label): string
    {
        if (!is_string($value) || !preg_match('/^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$/', $value)) {
            throw new RuntimeException("Invalid dotted name for {$label}.");
        }
        return $value;
    }

    private static function namespaceName(string $namespace): string
    {
        $parts = explode('\\', trim($namespace, '\\'));
        if (!$parts) {
            throw new RuntimeException('Invalid namespace.');
        }
        foreach ($parts as $part) {
            self::requiredIdentifier($part, 'namespace');
        }
        return implode('\\', $parts);
    }

    private static function buildContext(array $app, array $capabilities, array $uiSource, array $uiIr, array $processManifest, array $materialization, string $materializationName, string $target): array
    {
        $isPwa = $target === 'pwa';
        $adapterFile = $isPwa ? 'pwa.js' : 'simplecpp-webview.js';
        $hostTitle = self::phpString($app['title'] ?? $app['name'] ?? 'Descriptive App');
        $backend = is_array($capabilities['backend'] ?? null) ? $capabilities['backend'] : [];
        $backendBaseUrl = (string)($backend['baseUrl'] ?? ($isPwa ? './api' : ''));

        return [
            'app_name' => (string)($app['name'] ?? 'descriptive_app'),
            'app_title' => (string)($app['title'] ?? $app['name'] ?? 'Descriptive App'),
            'app_description' => (string)($app['description'] ?? ''),
            'target' => $target,
            'template_name' => $materializationName,
            'materialization_name' => $materializationName,
            'runtime_name' => (string)($materialization['runtime'] ?? 'descriptivejs-v1-shell'),
            'adapter_file' => $adapterFile,
            'adapter_kind' => $isPwa ? 'pwa' : 'simplecpp-webview',
            'backend_base_url_json' => json_encode($backendBaseUrl, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE),
            'backend_config_json' => self::json($backend),
            'pwa_head' => $isPwa ? '<link rel="manifest" href="./manifest.webmanifest">' : '',
            'pwa_service_worker' => $isPwa ? self::pwaServiceWorkerRegistration() : '',
            'ui_ir_json' => self::json($uiIr),
            'ui_states_json' => self::json($uiIr['uiStates'] ?? new stdClass()),
            'process_manifest_json' => self::json($processManifest),
            'ui_manifest_json' => self::json([
                'ui' => $uiIr['ui'],
                'target' => $target,
                'materializer' => 'materializers/materialize.php',
                'materialization' => $materializationName,
                'runtime' => $materialization['runtime'] ?? 'descriptivejs-v1-shell',
                'source' => 'src/ui/main/ui.json',
                'artifacts' => [],
                'diagnostics' => [],
            ]),
            'app_capabilities_json' => self::json($capabilities),
            'app_description_json' => self::json($app),
            'host_title_php' => $hostTitle,
            'host_target_php' => self::phpString($target),
            'ios_bundle_identifier' => self::bundleIdentifier((string)($app['name'] ?? 'descriptive_app')),
            'ios_executable_name' => self::pascalIdentifier((string)($app['name'] ?? 'DescriptiveApp')),
            'android_package' => self::androidPackage((string)($app['name'] ?? 'descriptive_app')),
            'android_package_path' => str_replace('.', '/', self::androidPackage((string)($app['name'] ?? 'descriptive_app'))),
            'android_activity' => 'DescriptiveWebViewActivity',
            'android_jni_prefix' => self::androidJniPrefix(self::androidPackage((string)($app['name'] ?? 'descriptive_app')), 'DescriptiveWebViewActivity'),
        ];
    }

    private static function collectLayers(string $repoRoot, string $appRoot, string $target): array
    {
        $layers = array_merge(
            self::collectComponentLayers($repoRoot . '/materializers/components', $target, 'component'),
            self::collectComponentLayers($appRoot . '/src/materializers/components', $target, 'app-component')
        );
        if ($layers === []) {
            throw new RuntimeException("No materializer components matched target {$target}.");
        }
        self::validateLayerComponentRequirements($layers, $target);
        return array_values(array_filter($layers, static fn(array $layer): bool => is_dir($layer['path'])));
    }

    private static function collectUiRenderers(array $layers): array
    {
        $renderers = [];
        foreach ($layers as $layer) {
            $component = $layer['component'] ?? [];
            $componentRenderers = $component['uiRenderers'] ?? [];
            if (!is_array($componentRenderers)) {
                throw new RuntimeException("Materializer component {$layer['selector']} uiRenderers must be an object.");
            }
            foreach ($componentRenderers as $nodeType => $renderer) {
                if (!is_string($nodeType) || $nodeType === '' || !is_array($renderer)) {
                    throw new RuntimeException("Materializer component {$layer['selector']} has an invalid UI renderer declaration.");
                }
                if (isset($renderers[$nodeType])) {
                    throw new RuntimeException("Duplicate UI renderer for node type {$nodeType}.");
                }
                $renderers[$nodeType] = [
                    'nodeType' => $nodeType,
                    'component' => (string)($component['name'] ?? $layer['selector']),
                    'renderer' => (string)($renderer['renderer'] ?? ''),
                    'source' => $renderer['source'] ?? null,
                    'shapeSource' => isset($renderer['shape']) && is_string($renderer['shape']) ? $renderer['shape'] : null,
                    'shape' => isset($renderer['shape']) && is_string($renderer['shape'])
                        ? self::readUiRendererShape((string)$component['root'], $renderer['shape'], $nodeType)
                        : null,
                ];
            }
        }
        ksort($renderers);
        return $renderers;
    }

    private static function readUiRendererShape(string $componentRoot, string $shapePath, string $nodeType): array
    {
        $path = self::resolveComponentPath($componentRoot, $shapePath);
        $shape = self::readJson($path);
        if (($shape['kind'] ?? null) !== 'openm3-ui-render-shape') {
            throw new RuntimeException("UI renderer shape {$shapePath} must have kind openm3-ui-render-shape.");
        }
        if (($shape['nodeType'] ?? null) !== $nodeType) {
            throw new RuntimeException("UI renderer shape {$shapePath} nodeType must be {$nodeType}.");
        }
        return $shape;
    }

    private static function collectComponentLayers(string $componentsRoot, string $target, string $kind): array
    {
        if (!is_dir($componentsRoot)) {
            return [];
        }

        $components = [];
        foreach (self::componentManifests($componentsRoot) as $manifestPath) {
            $component = self::readJson($manifestPath);
            if (!self::componentMatchesTarget($component, $target)) {
                continue;
            }
            $component['manifestPath'] = $manifestPath;
            $component['componentRoot'] = dirname($manifestPath);
            $component['kind'] = $kind;
            $components[] = $component;
        }

        usort($components, static function (array $a, array $b) use ($target): int {
            $aOrder = (int)($a['order'] ?? 100);
            $bOrder = (int)($b['order'] ?? 100);
            if ($aOrder !== $bOrder) {
                return $aOrder <=> $bOrder;
            }
            return self::componentSpecificity($a, $target) <=> self::componentSpecificity($b, $target);
        });
        $layers = [];
        foreach ($components as $component) {
            $files = $component['files'] ?? 'files';
            $filesList = is_array($files) ? $files : [$files];
            foreach ($filesList as $filesPath) {
                if (!is_string($filesPath) || $filesPath === '') {
                    throw new RuntimeException('Template component files must be a non-empty string.');
                }
                $layers[] = [
                    'kind' => $kind,
                    'selector' => (string)($component['name'] ?? basename($component['componentRoot'])),
                    'path' => self::resolveComponentPath($component['componentRoot'], $filesPath),
                    'pathMappings' => self::componentPathMappings($component),
                    'component' => [
                        'name' => (string)($component['name'] ?? basename($component['componentRoot'])),
                        'root' => $component['componentRoot'],
                        'layer' => (string)($component['layer'] ?? 'web'),
                        'provides' => $component['provides'] ?? [],
                        'requires' => $component['requires'] ?? [],
                        'uiRenderers' => $component['uiRenderers'] ?? [],
                    ],
                ];
            }
        }
        return $layers;
    }

    private static function componentPathMappings(array $component): array
    {
        $mappings = $component['pathMappings'] ?? $component['pathsMapping'] ?? $component['paths_mapping'] ?? ['./' => './'];
        if (!is_array($mappings) || $mappings === []) {
            throw new RuntimeException('Materializer component pathMappings must be a non-empty object.');
        }

        $normalized = [];
        foreach ($mappings as $sourcePrefix => $outputPrefix) {
            if (!is_string($sourcePrefix) || !is_string($outputPrefix) || $sourcePrefix === '') {
                throw new RuntimeException('Materializer component pathMappings keys and values must be non-empty strings.');
            }
            $sourcePrefix = self::normalizeMappingPrefix($sourcePrefix);
            $outputPrefix = self::normalizeMappingPrefix($outputPrefix);
            $normalized[$sourcePrefix] = $outputPrefix;
        }
        uksort($normalized, static fn(string $a, string $b): int => strlen($b) <=> strlen($a));
        return $normalized;
    }

    private static function normalizeMappingPrefix(string $path): string
    {
        $path = self::normalizeRelativePath($path);
        return $path === '' ? '' : rtrim($path, '/') . '/';
    }

    private static function displayPathMappings(array $pathMappings): array
    {
        $display = [];
        foreach ($pathMappings as $sourcePrefix => $outputPrefix) {
            $display[$sourcePrefix === '' ? './' : $sourcePrefix] = $outputPrefix === '' ? './' : $outputPrefix;
        }
        return $display;
    }

    private static function validateLayerComponentRequirements(array $layers, string $target): void
    {
        $selected = [];
        foreach ($layers as $layer) {
            $name = (string)($layer['component']['name'] ?? $layer['selector'] ?? '');
            if ($name !== '') {
                $selected[$name] = true;
            }
        }
        foreach ($layers as $layer) {
            $name = (string)($layer['component']['name'] ?? $layer['selector'] ?? '');
            $requires = $layer['component']['requires'] ?? [];
            if (!is_array($requires)) {
                throw new RuntimeException("Materializer component {$name} requires must be an array.");
            }
            foreach ($requires as $required) {
                if (!is_string($required) || $required === '') {
                    throw new RuntimeException("Materializer component {$name} has an invalid requirement.");
                }
                if (!isset($selected[$required])) {
                    throw new RuntimeException("Materializer component {$name} requires {$required}, but it was not selected for target {$target}.");
                }
            }
        }
    }

    private static function componentManifests(string $componentsRoot): array
    {
        $manifests = [];
        foreach (self::listFiles($componentsRoot) as $path) {
            if (basename($path) === 'component.json') {
                $manifests[] = $path;
            }
        }
        sort($manifests);
        return $manifests;
    }

    private static function componentMatchesTarget(array $component, string $target): bool
    {
        $targets = $component['targets'] ?? [$component['selector'] ?? '*'];
        if (!is_array($targets)) {
            $targets = [$targets];
        }
        foreach ($targets as $selector) {
            if (!is_string($selector)) {
                continue;
            }
            if ($selector === '*' || self::selectorMatches($selector, $target)) {
                return true;
            }
        }
        return false;
    }

    private static function componentSpecificity(array $component, string $target): int
    {
        $targets = $component['targets'] ?? [$component['selector'] ?? '*'];
        if (!is_array($targets)) {
            $targets = [$targets];
        }
        $score = 0;
        foreach ($targets as $selector) {
            if (!is_string($selector)) {
                continue;
            }
            if ($selector === '*') {
                $score = max($score, 1);
            } else {
                $score = max($score, self::selectorSpecificity($selector, $target));
            }
        }
        return $score;
    }

    private static function resolveComponentPath(string $componentRoot, string $filesPath): string
    {
        if (str_starts_with($filesPath, '/')) {
            return $filesPath;
        }
        return self::normalizeFilesystemPath($componentRoot . '/' . $filesPath);
    }

    private static function selectorMatches(string $selector, string $target): bool
    {
        foreach (explode('+', $selector) as $part) {
            $part = trim($part);
            if ($part === $target) {
                return true;
            }
            if (self::selectorPartMatchesFamily($part, $target)) {
                return true;
            }
        }
        return false;
    }

    private static function selectorSpecificity(string $selector, string $target): int
    {
        $score = 0;
        foreach (explode('+', $selector) as $part) {
            $part = trim($part);
            if ($part === $target) {
                $score = max($score, 1000 + strlen($part));
            } elseif (self::selectorPartMatchesFamily($part, $target)) {
                $score = max($score, 100 + strlen($part));
            }
        }
        return $score;
    }

    private static function selectorPartMatchesFamily(string $part, string $target): bool
    {
        if (str_ends_with($part, '-any')) {
            return str_starts_with($target, substr($part, 0, -3));
        }
        return str_ends_with($part, '*') && str_starts_with($target, substr($part, 0, -1));
    }

    private static function buildPlan(array $layers, string $target): array
    {
        $plan = [];
        foreach ($layers as $layer) {
            foreach (self::listFiles($layer['path']) as $file) {
                $relative = self::relativeTo($layer['path'], $file);
                $outputRelative = self::mapLayerOutputPath($relative, $layer['pathMappings'] ?? ['./' => './'], $layer['selector']);
                if (!isset($plan[$outputRelative])) {
                    $plan[$outputRelative] = ['path' => $file, 'sources' => []];
                }
                $plan[$outputRelative]['path'] = $file;
                $plan[$outputRelative]['sources'][] = [
                    'kind' => $layer['kind'],
                    'selector' => $layer['selector'],
                    'path' => $file,
                    'sourceRelative' => $relative,
                    'outputRelative' => $outputRelative,
                ];
            }
        }
        ksort($plan);
        return $plan;
    }

    private static function mapLayerOutputPath(string $relative, array $pathMappings, string $componentName): string
    {
        $relative = self::normalizeRelativePath($relative);
        foreach ($pathMappings as $sourcePrefix => $outputPrefix) {
            if ($sourcePrefix === '' || $relative === rtrim($sourcePrefix, '/') || str_starts_with($relative, $sourcePrefix)) {
                $suffix = $sourcePrefix === '' ? $relative : substr($relative, strlen($sourcePrefix));
                return self::normalizeRelativePath($outputPrefix . $suffix);
            }
        }
        throw new RuntimeException("No pathMapping matched {$relative} in component {$componentName}.");
    }

    private static function listFiles(string $root): array
    {
        if (!is_dir($root)) {
            return [];
        }
        $files = [];
        $iterator = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root, FilesystemIterator::SKIP_DOTS));
        foreach ($iterator as $file) {
            if ($file->isFile()) {
                $files[] = $file->getPathname();
            }
        }
        sort($files);
        return $files;
    }

    private static function outputPathForTemplatePath(string $path): string
    {
        return str_ends_with($path, '.tpl') ? substr($path, 0, -4) : $path;
    }

    private static function renderTemplate(string $content, array $context): string
    {
        return preg_replace_callback('/{{\s*([a-zA-Z0-9_]+)\s*}}/', static function (array $matches) use ($context): string {
            return array_key_exists($matches[1], $context) ? (string)$context[$matches[1]] : $matches[0];
        }, $content);
    }

    private static function parseArgs(array $argv): array
    {
        $options = [];
        for ($i = 1; $i < count($argv); $i++) {
            $arg = $argv[$i];
            if ($arg === '--all') {
                $options['all'] = true;
                continue;
            }
            if (str_starts_with($arg, '--')) {
                $key = substr($arg, 2);
                $value = $argv[$i + 1] ?? null;
                if ($value === null || str_starts_with($value, '--')) {
                    throw new RuntimeException("Missing value for --{$key}");
                }
                $options[$key] = $value;
                $i++;
                continue;
            }
            throw new RuntimeException("Unexpected argument: {$arg}");
        }
        return $options;
    }

    private static function mirrorDirectory(string $sourceRoot, string $targetRoot): array
    {
        if (!is_dir($sourceRoot)) {
            throw new RuntimeException('Missing directory to mirror: ' . $sourceRoot);
        }

        $written = [];
        foreach (self::listFiles($sourceRoot) as $sourcePath) {
            $relativePath = self::relativeTo($sourceRoot, $sourcePath);
            $targetPath = $targetRoot . '/' . $relativePath;
            self::ensureDir(dirname($targetPath));
            if (!copy($sourcePath, $targetPath)) {
                throw new RuntimeException('Failed to mirror file: ' . $sourcePath);
            }
            $written[] = self::relativeTo(dirname($targetRoot), $targetPath);
        }
        return $written;
    }

    private static function readJson(string $path): array
    {
        $raw = file_get_contents($path);
        if ($raw === false) {
            throw new RuntimeException('Failed to read JSON: ' . $path);
        }
        $data = json_decode($raw, true);
        if (!is_array($data)) {
            throw new RuntimeException('Invalid JSON: ' . $path . ' :: ' . json_last_error_msg());
        }
        return $data;
    }

    private static function json(mixed $value): string
    {
        return json_encode($value, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n";
    }

    private static function ensureCleanDir(string $dir): void
    {
        if (is_dir($dir)) {
            self::removeDir($dir);
        }
        self::ensureDir($dir);
    }

    private static function removeDir(string $dir): void
    {
        $iterator = new RecursiveIteratorIterator(
            new RecursiveDirectoryIterator($dir, FilesystemIterator::SKIP_DOTS),
            RecursiveIteratorIterator::CHILD_FIRST
        );
        foreach ($iterator as $file) {
            $file->isDir() ? rmdir($file->getPathname()) : unlink($file->getPathname());
        }
        rmdir($dir);
    }

    private static function ensureDir(string $dir): void
    {
        if (!is_dir($dir) && !mkdir($dir, 0775, true) && !is_dir($dir)) {
            throw new RuntimeException('Failed to create directory: ' . $dir);
        }
    }

    private static function resolvePath(string $repoRoot, string $path): string
    {
        if (str_starts_with($path, '/') || self::isWindowsAbsolutePath($path)) {
            return self::normalizeSlashes($path);
        }
        return self::normalizeSlashes($repoRoot . '/' . $path);
    }

    private static function isWindowsAbsolutePath(string $path): bool
    {
        return strlen($path) >= 3
            && ctype_alpha($path[0])
            && $path[1] === ':'
            && ($path[2] === '\\' || $path[2] === '/');
    }

    private static function relativeTo(string $base, string $path): string
    {
        $base = rtrim(self::normalizeSlashes($base), '/') . '/';
        $path = self::normalizeSlashes($path);
        return str_starts_with($path, $base) ? substr($path, strlen($base)) : $path;
    }

    private static function normalizeSlashes(string $path): string
    {
        return str_replace("\\", "/", $path);
    }

    private static function normalizeRelativePath(string $path): string
    {
        $parts = [];
        foreach (explode('/', self::normalizeSlashes($path)) as $part) {
            if ($part === '' || $part === '.') {
                continue;
            }
            if ($part === '..') {
                array_pop($parts);
                continue;
            }
            $parts[] = $part;
        }
        return implode('/', $parts);
    }

    private static function normalizeFilesystemPath(string $path): string
    {
        $path = self::normalizeSlashes($path);
        $prefix = '';
        if (str_starts_with($path, '/')) {
            $prefix = '/';
            $path = substr($path, 1);
        }

        $parts = [];
        foreach (explode('/', $path) as $part) {
            if ($part === '' || $part === '.') {
                continue;
            }
            if ($part === '..') {
                array_pop($parts);
                continue;
            }
            $parts[] = $part;
        }
        return $prefix . implode('/', $parts);
    }

    private static function phpString(string $value): string
    {
        return var_export($value, true);
    }

    private static function bundleIdentifier(string $name): string
    {
        return 'dev.openm3.' . self::identifierToken($name);
    }

    private static function androidPackage(string $name): string
    {
        return 'dev.openm3.' . self::identifierToken($name);
    }

    private static function pascalIdentifier(string $name): string
    {
        $parts = preg_split('/[^A-Za-z0-9]+/', $name) ?: [];
        $result = '';
        foreach ($parts as $part) {
            if ($part === '') {
                continue;
            }
            $result .= ucfirst(strtolower($part));
        }
        return $result !== '' ? $result : 'DescriptiveApp';
    }

    private static function apiPropertyName(string $name): string
    {
        $name = self::requiredIdentifier($name, 'api.name');
        return strtolower($name[0]) . substr($name, 1);
    }

    private static function identifierToken(string $name): string
    {
        $token = strtolower(preg_replace('/[^A-Za-z0-9_]+/', '_', $name) ?? 'descriptive_app');
        $token = trim($token, '_');
        if ($token === '') {
            return 'descriptive_app';
        }
        if (ctype_digit($token[0])) {
            return 'app_' . $token;
        }
        return $token;
    }

    private static function androidJniPrefix(string $packageName, string $className): string
    {
        return 'Java_' . str_replace(['_', '.'], ['_1', '_'], $packageName) . '_' . str_replace('_', '_1', $className);
    }

    private static function pwaServiceWorkerRegistration(): string
    {
        return <<<'HTML'
<script>
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('./service-worker.js').catch((error) => {
          console.warn('[descriptive-app] service worker registration failed', error);
        });
      });
    }
  </script>
HTML;
    }
}

try {
    exit(Materializer::main($argv));
} catch (Throwable $error) {
    fwrite(STDERR, '[materialize] ' . $error->getMessage() . PHP_EOL);
    exit(1);
}
