<?php

declare(strict_types=1);

final class OpenM3ProcessRuntime
{
    public function __construct(
        private array $manifest,
        private $actionHandler,
        private ?string $stateDir = null
    ) {
        $this->stateDir ??= sys_get_temp_dir() . '/openm3-processes';
        if (!is_dir($this->stateDir) && !mkdir($this->stateDir, 0775, true) && !is_dir($this->stateDir)) {
            throw new RuntimeException('Unable to create process state directory: ' . $this->stateDir);
        }
    }

    public static function fromManifestFile(string $manifestFile, callable $actionHandler, ?string $stateDir = null): self
    {
        $manifest = json_decode((string)file_get_contents($manifestFile), true);
        if (!is_array($manifest)) {
            throw new RuntimeException('Invalid Open M3 process manifest: ' . $manifestFile);
        }
        return new self($manifest, $actionHandler, $stateDir);
    }

    public function start(string $processId, array $input = [], array $options = []): array
    {
        $definition = $this->process($processId);
        $instanceId = (string)($options['instanceId'] ?? $this->deriveProcessId($definition, $input));
        $key = $processId . '?' . $instanceId;
        $instance = !($options['fresh'] ?? false) ? $this->load($key) : null;
        $instance ??= [
            'id' => $instanceId,
            'key' => $key,
            'process' => $processId,
            'status' => 'created',
            'data' => $definition['data'] ?? [],
            'input' => $input,
            'return' => $definition['return'] ?? [],
            'steps' => [],
        ];
        return $this->runLoop($instance, (string)($options['resumeAt'] ?? ($instance['path'] ?? '')), $input, $options['triggerKey'] ?? null);
    }

    public function resume(string $resumeKey, array $input = []): array
    {
        $wait = $this->loadWait($resumeKey);
        if ($wait) {
            return $this->start($wait['process'], $input, [
                'instanceId' => $wait['instanceId'],
                'resumeAt' => $wait['step'],
                'triggerKey' => $resumeKey,
            ]);
        }
        $schedule = $this->loadSchedule($resumeKey);
        if ($schedule) {
            return $this->start($schedule['process'], $input, [
                'instanceId' => $schedule['instanceId'],
                'resumeAt' => $schedule['step'],
                'triggerKey' => $resumeKey,
                'scheduleKey' => $resumeKey,
            ]);
        }
        throw new RuntimeException('Unknown process resume key: ' . $resumeKey);
    }

    public function schedules(): array
    {
        return $this->listSchedules();
    }

    public function dueSchedules(DateTimeInterface|string|null $now = null): array
    {
        $timestamp = $now instanceof DateTimeInterface ? $now->getTimestamp() : strtotime((string)($now ?? 'now'));
        $timestamp = $timestamp ?: time();
        return array_values(array_filter($this->listSchedules(), static function (array $entry) use ($timestamp): bool {
            $runAt = strtotime((string)($entry['value']['runAt'] ?? ''));
            return $runAt !== false && $runAt <= $timestamp;
        }));
    }

    private function runLoop(array $instance, string $startPath, array $input, ?string $triggerKey): array
    {
        $definition = $this->process($instance['process']);
        $path = $startPath;
        $initialPath = $path;
        $action = 'run';
        $instance['status'] = 'running';

        while ($action) {
            $stepDefinition = $this->stepDefinition($definition, $path);
            if (!$stepDefinition) {
                throw new RuntimeException('Unable to resolve process step: ' . $instance['process'] . ':' . $path);
            }
            $step =& $this->ensureStep($instance, $path);
            $step['input'] = $input;

            if ($action === 'run') {
                if (!$this->testStep($stepDefinition, $instance, $step)) {
                    $action = 'finish-no-run';
                    continue;
                }
                $instance['path'] = $path;
                $this->save($instance);

                if (isset($stepDefinition['wait']) && (!$triggerKey || $initialPath !== $path)) {
                    $waitKey = $this->saveWait($instance, $path, $stepDefinition['wait']);
                    $instance['status'] = 'waiting';
                    $instance['wait'] = ['key' => $waitKey, 'step' => $path, 'definition' => $stepDefinition['wait']];
                    $this->save($instance);
                    return $instance;
                }

                if (isset($stepDefinition['schedule']) && (!$triggerKey || $initialPath !== $path)) {
                    $schedule = $this->normalizeSchedule($stepDefinition['schedule']);
                    $scheduleKey = $this->saveSchedule($instance, $path, $schedule);
                    $instance['status'] = 'scheduled';
                    $instance['schedule'] = ['key' => $scheduleKey, 'step' => $path, 'definition' => $schedule, 'runAt' => $schedule['runAt']];
                    $this->save($instance);
                    return $instance;
                }

                if (isset($stepDefinition['run'])) {
                    $this->executeRun($stepDefinition['run'], $instance, $step, $path);
                    if ($triggerKey && $initialPath === $path) {
                        $this->removeWait($triggerKey);
                        $this->removeSchedule($triggerKey);
                    }
                }

                if (isset($stepDefinition['goto'])) {
                    $path = $this->siblingPath($path, (string)$stepDefinition['goto']);
                    $action = 'run';
                    continue;
                }

                $firstChild = $this->firstStepName($stepDefinition['steps'] ?? null);
                if ($firstChild) {
                    $path = $path ? $path . '.' . $firstChild : $firstChild;
                    $action = 'run';
                } else {
                    $action = 'finish';
                }
                continue;
            }

            if ($action === 'finish' || $action === 'finish-no-run') {
                if ($action === 'finish' && isset($stepDefinition['finish'])) {
                    $this->executeRun($stepDefinition['finish'], $instance, $step, $path);
                }
                $next = $this->nextSiblingPath($definition, $path);
                if ($next) {
                    $path = $next;
                    $action = 'run';
                    continue;
                }
                $parent = $this->parentPath($path);
                if ($parent !== null) {
                    $path = $parent;
                    $action = 'finish';
                    continue;
                }
                $instance['status'] = 'finished';
                $instance['path'] = $path;
                $this->save($instance);
                return $instance;
            }
        }
        return $instance;
    }

    private function executeRun(array|string $runDefinition, array $instance, array $step, string $path): mixed
    {
        if (is_string($runDefinition)) {
            $runDefinition = ['action' => $runDefinition];
        }
        if (!isset($runDefinition['action'])) {
            return null;
        }
        $payload = array_replace_recursive($runDefinition['payload'] ?? [], [
            'process' => ['id' => $instance['process'], 'instanceId' => $instance['id'], 'key' => $instance['key'], 'step' => $path],
            'input' => $step['input'] ?? [],
        ]);
        return ($this->actionHandler)($runDefinition['action'], $payload, $instance, $step);
    }

    private function process(string $processId): array
    {
        $process = $this->manifest['processes'][$processId] ?? null;
        if (!is_array($process)) {
            throw new RuntimeException('Unknown process: ' . $processId);
        }
        return $process;
    }

    private function deriveProcessId(array $definition, array $input): string
    {
        $identity = $definition['identity'] ?? [];
        if (($identity['strategy'] ?? null) === 'singleton') {
            return 'singleton';
        }
        if (isset($identity['from']) && ($value = $this->readPath(['input' => $input], (string)$identity['from'])) !== null && $value !== '') {
            return (string)$value;
        }
        return json_encode($input, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) ?: 'default';
    }

    private function stepDefinition(array $definition, string $path): ?array
    {
        if ($path === '') {
            return $definition;
        }
        $current = $definition;
        foreach (array_filter(explode('.', $path)) as $part) {
            $current = $current['steps'][$part] ?? null;
            if (!is_array($current)) {
                return null;
            }
        }
        return $current;
    }

    private function &ensureStep(array &$instance, string $path): array
    {
        if ($path === '') {
            return $instance;
        }
        $current =& $instance;
        foreach (array_filter(explode('.', $path)) as $part) {
            $current['steps'] ??= [];
            $current['steps'][$part] ??= ['tag' => $part, 'data' => [], 'input' => [], 'return' => [], 'steps' => []];
            $current =& $current['steps'][$part];
        }
        return $current;
    }

    private function testStep(array $stepDefinition, array $instance, array $step): bool
    {
        $test = $stepDefinition['test'] ?? $stepDefinition['when'] ?? null;
        if (!$test) {
            return true;
        }
        if (isset($test['path'])) {
            $value = $this->readPath(['instance' => $instance, 'step' => $step, 'input' => $step['input'] ?? [], 'data' => $step['data'] ?? []], (string)$test['path']);
            if (array_key_exists('equals', $test)) {
                return $value === $test['equals'];
            }
            if (array_key_exists('notEquals', $test)) {
                return $value !== $test['notEquals'];
            }
            return (bool)$value;
        }
        return true;
    }

    private function normalizeSchedule(array|string $scheduleDefinition): array
    {
        $schedule = is_string($scheduleDefinition) ? ['runAt' => $scheduleDefinition] : $scheduleDefinition;
        if (!isset($schedule['runAt'])) {
            if (isset($schedule['delaySeconds'])) {
                $schedule['runAt'] = gmdate('c', time() + (int)$schedule['delaySeconds']);
            } elseif (isset($schedule['delayMs'])) {
                $schedule['runAt'] = gmdate('c', time() + (int)ceil(((int)$schedule['delayMs']) / 1000));
            } else {
                throw new RuntimeException('Process schedule requires runAt, delaySeconds, or delayMs.');
            }
        }
        $timestamp = strtotime((string)$schedule['runAt']);
        if ($timestamp === false) {
            throw new RuntimeException('Invalid process schedule runAt: ' . (string)$schedule['runAt']);
        }
        $schedule['runAt'] = gmdate('c', $timestamp);
        return $schedule;
    }

    private function readPath(array $source, string $path): mixed
    {
        $value = $source;
        foreach (array_filter(explode('.', $path)) as $part) {
            if (!is_array($value) || !array_key_exists($part, $value)) {
                return null;
            }
            $value = $value[$part];
        }
        return $value;
    }

    private function firstStepName(mixed $steps): ?string
    {
        return is_array($steps) && $steps ? (string)array_key_first($steps) : null;
    }

    private function nextSiblingPath(array $definition, string $path): ?string
    {
        if ($path === '') {
            return null;
        }
        $parent = $this->parentPath($path);
        $parts = array_filter(explode('.', $path));
        $tag = end($parts);
        $parentDefinition = $this->stepDefinition($definition, $parent ?? '');
        $names = array_keys($parentDefinition['steps'] ?? []);
        $index = array_search($tag, $names, true);
        if ($index === false || $index + 1 >= count($names)) {
            return null;
        }
        return $parent ? $parent . '.' . $names[$index + 1] : $names[$index + 1];
    }

    private function siblingPath(string $path, string $sibling): string
    {
        $parent = $this->parentPath($path);
        return $parent ? $parent . '.' . $sibling : $sibling;
    }

    private function parentPath(string $path): ?string
    {
        if ($path === '') {
            return null;
        }
        $parts = array_filter(explode('.', $path));
        array_pop($parts);
        return $parts ? implode('.', $parts) : '';
    }

    private function save(array $instance): void
    {
        file_put_contents($this->stateFile($instance['key']), json_encode($instance, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    }

    private function load(string $key): ?array
    {
        $file = $this->stateFile($key);
        return is_file($file) ? json_decode((string)file_get_contents($file), true) : null;
    }

    private function saveWait(array $instance, string $step, mixed $wait): string
    {
        $waitKey = $instance['key'] . '/' . $step;
        file_put_contents($this->waitFile($waitKey), json_encode(['process' => $instance['process'], 'instanceId' => $instance['id'], 'key' => $instance['key'], 'step' => $step, 'wait' => $wait], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
        return $waitKey;
    }

    private function loadWait(string $waitKey): ?array
    {
        $file = $this->waitFile($waitKey);
        return is_file($file) ? json_decode((string)file_get_contents($file), true) : null;
    }

    private function removeWait(string $waitKey): void
    {
        $file = $this->waitFile($waitKey);
        if (is_file($file)) {
            unlink($file);
        }
    }

    private function saveSchedule(array $instance, string $step, array $schedule): string
    {
        $scheduleKey = $instance['key'] . '/' . $step;
        file_put_contents($this->scheduleFile($scheduleKey), json_encode(['process' => $instance['process'], 'instanceId' => $instance['id'], 'key' => $scheduleKey, 'instanceKey' => $instance['key'], 'step' => $step, 'schedule' => $schedule, 'runAt' => $schedule['runAt']], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
        return $scheduleKey;
    }

    private function loadSchedule(string $scheduleKey): ?array
    {
        $file = $this->scheduleFile($scheduleKey);
        return is_file($file) ? json_decode((string)file_get_contents($file), true) : null;
    }

    private function removeSchedule(string $scheduleKey): void
    {
        $file = $this->scheduleFile($scheduleKey);
        if (is_file($file)) {
            unlink($file);
        }
    }

    private function listSchedules(): array
    {
        $entries = [];
        foreach (glob($this->stateDir . '/schedule-*.json') ?: [] as $file) {
            $value = json_decode((string)file_get_contents($file), true);
            if (is_array($value)) {
                $entries[] = ['key' => (string)($value['key'] ?? ''), 'value' => $value];
            }
        }
        return $entries;
    }

    private function stateFile(string $key): string
    {
        return $this->stateDir . '/process-' . sha1($key) . '.json';
    }

    private function waitFile(string $waitKey): string
    {
        return $this->stateDir . '/wait-' . sha1($waitKey) . '.json';
    }

    private function scheduleFile(string $scheduleKey): string
    {
        return $this->stateDir . '/schedule-' . sha1($scheduleKey) . '.json';
    }
}
