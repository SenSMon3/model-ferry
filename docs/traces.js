window.FERRY_TRACES = [
  {
    "id": "steady",
    "budgetMs": 250,
    "route": "primary",
    "attempts": 1,
    "http": 200,
    "events": [
      {
        "ms": 0.0,
        "lane": "client",
        "kind": "send",
        "detail": "POST /v1/chat/completions"
      },
      {
        "ms": 6.47,
        "lane": "primary",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 6.58,
        "lane": "primary",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 42.3,
        "lane": "primary",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 43.16,
        "lane": "client",
        "kind": "headers",
        "detail": "HTTP 200 via primary"
      },
      {
        "ms": 43.3,
        "lane": "client",
        "kind": "role",
        "detail": "Received the selected role"
      },
      {
        "ms": 43.32,
        "lane": "client",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 73.89,
        "lane": "primary",
        "kind": "token",
        "detail": " 04"
      },
      {
        "ms": 74.41,
        "lane": "client",
        "kind": "token",
        "detail": " 04"
      },
      {
        "ms": 104.63,
        "lane": "primary",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 105.14,
        "lane": "client",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 135.95,
        "lane": "primary",
        "kind": "finish",
        "detail": "Sent stop, usage and [DONE]"
      },
      {
        "ms": 136.86,
        "lane": "client",
        "kind": "usage",
        "detail": "9 fixture tokens"
      },
      {
        "ms": 137.08,
        "lane": "client",
        "kind": "done",
        "detail": "[DONE]"
      }
    ]
  },
  {
    "id": "slow",
    "budgetMs": 250,
    "route": "backup",
    "attempts": 2,
    "http": 200,
    "events": [
      {
        "ms": 0.0,
        "lane": "client",
        "kind": "send",
        "detail": "POST /v1/chat/completions"
      },
      {
        "ms": 3.18,
        "lane": "primary",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 3.27,
        "lane": "primary",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 259.97,
        "lane": "primary",
        "kind": "close",
        "detail": "Upstream generator closed"
      },
      {
        "ms": 260.83,
        "lane": "backup",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 260.93,
        "lane": "backup",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 288.76,
        "lane": "backup",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 289.47,
        "lane": "client",
        "kind": "headers",
        "detail": "HTTP 200 via backup"
      },
      {
        "ms": 289.6,
        "lane": "client",
        "kind": "role",
        "detail": "Received the selected role"
      },
      {
        "ms": 289.62,
        "lane": "client",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 319.5,
        "lane": "backup",
        "kind": "token",
        "detail": " 07"
      },
      {
        "ms": 320.1,
        "lane": "client",
        "kind": "token",
        "detail": " 07"
      },
      {
        "ms": 365.37,
        "lane": "backup",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 365.87,
        "lane": "client",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 396.13,
        "lane": "backup",
        "kind": "finish",
        "detail": "Sent stop, usage and [DONE]"
      },
      {
        "ms": 397.12,
        "lane": "client",
        "kind": "usage",
        "detail": "9 fixture tokens"
      },
      {
        "ms": 397.35,
        "lane": "client",
        "kind": "done",
        "detail": "[DONE]"
      }
    ]
  },
  {
    "id": "broken",
    "budgetMs": 250,
    "route": "primary",
    "attempts": 1,
    "http": 200,
    "events": [
      {
        "ms": 0.0,
        "lane": "client",
        "kind": "send",
        "detail": "POST /v1/chat/completions"
      },
      {
        "ms": 3.27,
        "lane": "primary",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 3.44,
        "lane": "primary",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 43.07,
        "lane": "primary",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 44.22,
        "lane": "client",
        "kind": "headers",
        "detail": "HTTP 200 via primary"
      },
      {
        "ms": 44.38,
        "lane": "client",
        "kind": "role",
        "detail": "Received the selected role"
      },
      {
        "ms": 44.4,
        "lane": "client",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 74.07,
        "lane": "primary",
        "kind": "eof",
        "detail": "Closed without [DONE]"
      },
      {
        "ms": 75.03,
        "lane": "client",
        "kind": "error",
        "detail": "truncated_stream"
      }
    ]
  },
  {
    "id": "invalid",
    "budgetMs": 250,
    "route": "backup",
    "attempts": 2,
    "http": 200,
    "events": [
      {
        "ms": 0.0,
        "lane": "client",
        "kind": "send",
        "detail": "POST /v1/chat/completions"
      },
      {
        "ms": 3.57,
        "lane": "primary",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 3.68,
        "lane": "primary",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 32.62,
        "lane": "primary",
        "kind": "bad",
        "detail": "Sent malformed JSON"
      },
      {
        "ms": 35.53,
        "lane": "backup",
        "kind": "open",
        "detail": "Received the request"
      },
      {
        "ms": 35.74,
        "lane": "backup",
        "kind": "role",
        "detail": "Sent the assistant role"
      },
      {
        "ms": 63.37,
        "lane": "backup",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 64.16,
        "lane": "client",
        "kind": "headers",
        "detail": "HTTP 200 via backup"
      },
      {
        "ms": 64.28,
        "lane": "client",
        "kind": "role",
        "detail": "Received the selected role"
      },
      {
        "ms": 64.3,
        "lane": "client",
        "kind": "token",
        "detail": "Pier"
      },
      {
        "ms": 94.28,
        "lane": "backup",
        "kind": "token",
        "detail": " 07"
      },
      {
        "ms": 94.79,
        "lane": "client",
        "kind": "token",
        "detail": " 07"
      },
      {
        "ms": 140.4,
        "lane": "backup",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 141.27,
        "lane": "client",
        "kind": "token",
        "detail": " is open."
      },
      {
        "ms": 171.99,
        "lane": "backup",
        "kind": "finish",
        "detail": "Sent stop, usage and [DONE]"
      },
      {
        "ms": 173.06,
        "lane": "client",
        "kind": "usage",
        "detail": "9 fixture tokens"
      },
      {
        "ms": 173.29,
        "lane": "client",
        "kind": "done",
        "detail": "[DONE]"
      }
    ]
  }
];
