export default {
    "kind": "descriptive-ui-ir",
    "version": 1,
    "source": "src/ui/main/ui.json",
    "ui": "main",
    "viewModel": {
        "title": "Hello World!",
        "intro": "This UI was rendered from a descriptive JSON source and hydrated through a tiny MVVM runtime shell.",
        "status": "Initial view-model data is bound.",
        "greetingMessage": "Greeting will load from the backend.",
        "greetingSource": "No backend source loaded yet."
    },
    "components": {},
    "uiStates": {},
    "root": {
        "type": "view",
        "id": "hello_root",
        "layout": "stack",
        "children": [
            {
                "type": "text",
                "id": "hello_title",
                "variant": "title",
                "bind": "viewModel.title",
                "placeholder": "Untitled"
            },
            {
                "type": "text",
                "id": "hello_body",
                "bind": "viewModel.intro",
                "placeholder": "Intro text will appear here."
            },
            {
                "type": "text",
                "id": "hello_status",
                "bind": "viewModel.status",
                "placeholder": "Waiting for view-model data."
            },
            {
                "type": "text",
                "id": "hello_db_message",
                "bind": "viewModel.greetingMessage",
                "placeholder": "Backend greeting will appear here."
            },
            {
                "type": "text",
                "id": "hello_db_source",
                "bind": "viewModel.greetingSource",
                "placeholder": "Backend source will appear here."
            },
            {
                "type": "button",
                "id": "hello_load_greeting",
                "label": "Load Greeting",
                "action": "hello.loadGreeting"
            },
            {
                "type": "button",
                "id": "hello_ping",
                "label": "Ping",
                "action": "hello.ping"
            },
            {
                "type": "text",
                "id": "hello_result",
                "bind": "lastAction.message",
                "placeholder": "Action result will appear here."
            }
        ]
    }
}
;
