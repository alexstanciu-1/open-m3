<?php
declare(strict_types=1);

use scpp\compiler\{flavor, source_file, Source_Frontend};

function openm3_open_model(string $boot, string $path, string $bytes): Closure|string
{
    try {
        require_once $boot;
        static $frontend = new Source_Frontend();
        $source = new source_file($path, $bytes, flavor::js);
    } catch (Throwable $error) {
        return $error->getMessage();
    }
    return static function (int $offset) use ($frontend, $source): array|string {
        try {
            $fn = $frontend->js_function_fragment($source, $offset);
        } catch (Throwable $error) {
            return $error->getMessage();
        }
        $descriptor = [
            'kind' => 'function',
            'params' => array_map(static fn($p) => $p->short_name, $fn->parameters),
            'body' => [$fn->body->byte_start(), $fn->body->byte_end()],
            'resume' => $fn->byte_end(),
        ];
        return [$fn->byte_end(), json_encode($descriptor, JSON_THROW_ON_ERROR)];
    };
}
