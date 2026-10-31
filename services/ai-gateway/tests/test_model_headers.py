"""SEC-10: every chat and embeddings response names the model and the setup that produced it."""

CHAT = {"messages": [{"role": "user", "content": "Sveiki"}]}
EMBED = {"input": "Sveiki"}
PUBLIC = {"X-Data-Classification": "public"}


def test_chat_names_the_model_and_the_config_version(make_client):
    client = make_client(chat_model="chat-x", config_version="cfg-7")
    response = client.post("/v1/chat/completions", json=CHAT, headers=PUBLIC)
    assert response.headers["X-AI-Model"]
    assert response.headers["X-AI-Model-Version"] == "cfg-7"


def test_embeddings_name_the_model_and_the_config_version(make_client):
    client = make_client(embedding_model="embed-x", config_version="cfg-7")
    response = client.post("/v1/embeddings", json=EMBED, headers=PUBLIC)
    assert response.headers["X-AI-Model"]
    assert response.headers["X-AI-Model-Version"] == "cfg-7"


def test_a_refused_request_carries_no_model_headers(make_client):
    client = make_client(provider_locality="public_cloud", hosted_showcase=True)
    response = client.post("/v1/chat/completions", json=CHAT)
    assert response.status_code == 403
    assert "X-AI-Model" not in response.headers
