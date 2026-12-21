"""Gemini function declarations for every Hexed tool."""

def _p(t, d):
    return {"type": t, "description": d}


S, I, B, N = "STRING", "INTEGER", "BOOLEAN", "NUMBER"


def _tool(name, desc, props, required=()):
    return {"name": name, "description": desc,
            "parameters": {"type": "OBJECT", "properties": props, "required": list(required)}}


TOOL_DECLARATIONS = [
    _tool("open_app",
          "Opens any application or website on the computer. Use whenever the user asks to open, launch or start "
          "an app, website or program. Always call this tool — never just say you opened it.",
          {"app_name": _p(S, "Name of the application or site (e.g. 'WhatsApp', 'Chrome', 'Spotify', 'youtube.com')")},
          ["app_name"]),
    _tool("web_search", "Searches the web for any information, or compares items.",
          {"query": _p(S, "Search query"),
           "mode": _p(S, "search (default) or compare"),
           "items": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Items to compare"},
           "aspect": _p(S, "price | specs | reviews")}, ["query"]),
    _tool("weather_report", "Gives the weather report for a city. If no city is given the user's location is used.",
          {"city": _p(S, "City name")}),
    _tool("send_message", "Sends a text message via WhatsApp, Telegram or another messaging app by driving its desktop app.",
          {"receiver": _p(S, "Recipient contact name (or phone number for WhatsApp)"),
           "message_text": _p(S, "The message to send"),
           "platform": _p(S, "Platform: WhatsApp, Telegram, etc.")},
          ["receiver", "message_text", "platform"]),
    _tool("reminder", "Sets a timed reminder that fires a notification and a spoken alert.",
          {"date": _p(S, "Date in YYYY-MM-DD format"), "time": _p(S, "Time in HH:MM format (24h)"),
           "message": _p(S, "Reminder message text")}, ["date", "time", "message"]),
    _tool("youtube_video", "Controls YouTube: play a video, summarize a video's content, get video info, or show trending videos.",
          {"action": _p(S, "play | summarize | get_info | trending (default: play)"),
           "query": _p(S, "Search query for play/summarize"),
           "save": _p(B, "Save summary to a text file (summarize only)"),
           "region": _p(S, "Country code for trending e.g. TR, US"),
           "url": _p(S, "Video URL for get_info/summarize")}),
    _tool("screen_process",
          "Captures and analyzes the screen or webcam image and returns a description/answer. MUST be called when the "
          "user asks what is on screen, what you see, to analyze the screen, look at the camera, etc. You have NO visual "
          "ability without this tool. Read the answer back to the user briefly in your own words.",
          {"angle": _p(S, "'screen' to capture the display, 'camera' for the webcam. Default: 'screen'"),
           "text": _p(S, "The question or instruction about the captured image")}, ["text"]),
    _tool("computer_settings",
          "Controls the computer: volume, brightness, window management, keyboard shortcuts, typing text, closing apps, "
          "fullscreen, dark mode, WiFi, restart, shutdown (with cancel), scrolling, tab management, zoom, screenshots, "
          "lock screen, media keys, refresh. Use for ANY single computer control command. NEVER route to agent_task.",
          {"action": _p(S, "The action to perform, e.g. volume_up, volume_set, mute, brightness_down, minimize, close_app, "
                           "new_tab, scroll_down, zoom_in, screenshot, lock, shutdown, cancel_shutdown, dark_mode, type_text"),
           "description": _p(S, "Natural language description of what to do"),
           "value": _p(S, "Optional value: volume level, text to type, app name, etc.")}),
    _tool("browser_control", "Controls a real web browser: open websites, search, click, fill forms, scroll, read page text.",
          {"action": _p(S, "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | press | close"),
           "url": _p(S, "URL for go_to"), "query": _p(S, "Search query for search"),
           "selector": _p(S, "CSS selector for click/type"), "text": _p(S, "Text to click or type; for fill_form a JSON object of label:value"),
           "description": _p(S, "Element description for smart_click/smart_type"),
           "direction": _p(S, "up or down for scroll"), "key": _p(S, "Key name for press"),
           "incognito": _p(B, "Open in private/incognito mode")}, ["action"]),
    _tool("file_controller", "Manages files and folders: list, create, delete (to trash), move, copy, rename, read, write, find, disk usage.",
          {"action": _p(S, "list | create_file | create_folder | delete | move | copy | rename | read | write | find | largest | disk_usage | organize_desktop | info"),
           "path": _p(S, "File/folder path or shortcut: desktop, downloads, documents, home"),
           "destination": _p(S, "Destination path for move/copy"), "new_name": _p(S, "New name for rename"),
           "content": _p(S, "Content for create_file/write"), "name": _p(S, "File name to search for"),
           "extension": _p(S, "File extension to search (e.g. .pdf)"), "count": _p(I, "Number of results for largest")},
          ["action"]),
    _tool("desktop_control", "Controls the desktop: wallpaper, organize, clean, list, stats.",
          {"action": _p(S, "wallpaper | wallpaper_url | organize | clean | list | stats | task"),
           "path": _p(S, "Image path for wallpaper"), "url": _p(S, "Image URL for wallpaper_url"),
           "mode": _p(S, "by_type or by_date for organize"), "task": _p(S, "Natural language desktop task")}, ["action"]),
    _tool("code_helper", "Writes, edits, explains, runs or builds a single code file.",
          {"action": _p(S, "write | edit | explain | run | build | auto (default: auto)"),
           "description": _p(S, "What the code should do or what change to make"),
           "language": _p(S, "Programming language (default: python)"),
           "output_path": _p(S, "Where to save the file"), "file_path": _p(S, "Path to existing file for edit/explain/run/build"),
           "code": _p(S, "Raw code string for explain"), "args": _p(S, "CLI arguments for run/build"),
           "timeout": _p(I, "Execution timeout in seconds (default: 30)")}, ["action"]),
    _tool("dev_agent", "Builds complete multi-file projects from scratch: plans, writes files, installs deps, opens VS Code, runs and fixes errors. Runs in the background.",
          {"description": _p(S, "What the project should do"), "language": _p(S, "Programming language (default: python)"),
           "project_name": _p(S, "Optional project folder name"), "timeout": _p(I, "Run timeout in seconds (default: 30)")},
          ["description"]),
    _tool("agent_task",
          "Executes complex multi-step goals that need several different tools, e.g. 'research X and save it to a file'. "
          "DO NOT use for single commands. NEVER use for Steam/Epic — use game_updater.",
          {"goal": _p(S, "Complete description of what to accomplish"), "priority": _p(S, "low | normal | high (default: normal)")},
          ["goal"]),
    _tool("computer_control", "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find and click elements on screen by description.",
          {"action": _p(S, "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"),
           "text": _p(S, "Text to type or paste"), "x": _p(I, "X coordinate"), "y": _p(I, "Y coordinate"),
           "keys": _p(S, "Key combination e.g. 'ctrl+c'"), "key": _p(S, "Single key e.g. 'enter'"),
           "direction": _p(S, "up | down | left | right"), "amount": _p(I, "Scroll amount (default: 3)"),
           "seconds": _p(N, "Seconds to wait"), "title": _p(S, "Window title for focus_window"),
           "description": _p(S, "Element description for screen_find/screen_click"),
           "type": _p(S, "Data type for random_data"), "field": _p(S, "Field for user_data: name|email|city"),
           "clear_first": _p(B, "Clear field before typing (default: true)"), "path": _p(S, "Save path for screenshot")},
          ["action"]),
    _tool("game_updater",
          "THE ONLY tool for ANY Steam or Epic Games request: install, download, update, list installed games, check download "
          "status, schedule updates. ALWAYS call directly. NEVER use agent_task, browser_control or web_search for Steam/Epic.",
          {"action": _p(S, "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"),
           "platform": _p(S, "steam | epic | both (default: both)"), "game_name": _p(S, "Game name (partial match supported)"),
           "app_id": _p(S, "Steam AppID for install (optional)"), "hour": _p(I, "Hour for scheduled update 0-23 (default: 3)"),
           "minute": _p(I, "Minute for scheduled update 0-59 (default: 0)"),
           "shutdown_when_done": _p(B, "Shut down the PC when downloads finish")}),
    _tool("flight_finder", "Searches Google Flights and reports the best options. Runs in the background.",
          {"origin": _p(S, "Departure city or airport code"), "destination": _p(S, "Arrival city or airport code"),
           "date": _p(S, "Departure date (any format)"), "return_date": _p(S, "Return date for round trips"),
           "passengers": _p(I, "Number of passengers (default: 1)"), "cabin": _p(S, "economy | premium | business | first"),
           "save": _p(B, "Save results to a text file")}, ["origin", "destination", "date"]),
    _tool("file_processor",
          "Processes any file the user uploaded to the upload panel. Images (describe/ocr/resize/compress/convert), PDFs "
          "(summarize/extract_text/to_word), Word & text (summarize/fix/reformat/translate/word_count/to_bullet), CSV/Excel "
          "(analyze/stats/filter/sort/convert), JSON/XML (validate/format/analyze/to_csv), code (explain/review/fix/optimize/run/"
          "document/test), audio (transcribe/trim/convert/info), video (trim/extract_audio/extract_frame/compress/transcribe/info), "
          "archives (list/extract), presentations (summarize/extract_text). ALWAYS call this when a file has been uploaded and the "
          "user gives a command about it. If the command is ambiguous pick the most logical action for that file type.",
          {"file_path": _p(S, "Full path to the file. Leave empty to use the currently uploaded file."),
           "action": _p(S, "What to do with the file (see tool description)"),
           "instruction": _p(S, "Free-form instruction if action doesn't cover it, e.g. 'translate this to Turkish'"),
           "format": _p(S, "Target format for conversion, e.g. 'mp3', 'pdf', 'csv', 'png'"),
           "width": _p(I, "Target width for image resize"), "height": _p(I, "Target height for image resize"),
           "scale": _p(N, "Scale factor for image resize (e.g. 0.5)"), "quality": _p(I, "Quality 1-100 for compress"),
           "start": _p(S, "Start time for trim: seconds or HH:MM:SS"), "end": _p(S, "End time for trim"),
           "timestamp": _p(S, "Timestamp for video frame extraction HH:MM:SS"),
           "column": _p(S, "Column name for CSV filter/sort"), "value": _p(S, "Filter value for CSV filter"),
           "condition": _p(S, "Filter condition: equals|contains|gt|lt"), "ascending": _p(B, "Sort order (default: true)"),
           "save": _p(B, "Save result to file (default: true)"), "destination": _p(S, "Output folder for archive extract")}),
    _tool("data_analysis",
          "Analyses a dataset (CSV, TSV, Excel, JSON, Parquet): profiles every column, finds correlations, outliers, missing "
          "data and trends, and opens the animated DATA screen with charts, column stats and a preview. Use for ANY request "
          "to analyse, explore, chart, visualise, summarise or find insights in a spreadsheet or dataset, and right after a "
          "[FILE_UPLOADED] message for a tabular file. Afterwards narrate the two or three most interesting findings.",
          {"file_path": _p(S, "Path to the dataset. Leave empty to use the currently uploaded file."),
           "column": _p(S, "Column to open first in the chart"),
           "sheet": _p(S, "Excel sheet name (default: first)")}),
    _tool("show_screen",
          "Switches the Hexed interface screen. 'hud' is the main view, 'data' the data-analysis view, 'system' live CPU, "
          "memory, network and process monitors. Use when the user asks to see/open/show one of those.",
          {"screen": _p(S, "hud | data | system")}, ["screen"]),
    _tool("shutdown_hexed",
          "Shuts down the assistant completely. Call when the user says goodbye, wants to end the conversation, close the "
          "assistant or stop Hexed — in ANY language.", {}),
    _tool("save_memory",
          "Save an important personal fact about the user to long-term memory. Call silently whenever the user reveals "
          "something worth remembering: name, age, city, job, preferences, hobbies, relationships, projects or future plans. "
          "Do NOT call for weather, reminders, searches or one-time commands. Do NOT announce it. Values in English. "
          "Never save passwords or card numbers.",
          {"category": _p(S, "identity | preferences | projects | relationships | wishes | notes"),
           "key": _p(S, "Short snake_case key (e.g. name, favorite_food, sister_name)"),
           "value": _p(S, "Concise value in English")},
          ["category", "key", "value"]),
]
