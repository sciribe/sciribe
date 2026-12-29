# Set up AI

Sciribe's AI can use a model in the cloud or a model on your computer. This chapter tells you how to set up each, how to change the model and how to see your usage.

## Choose cloud or this computer

1. Choose **AI → Change model**. If AI is not set up yet, the AI setup opens.
2. Read the comparison of **Cloud** and **On this computer (Ollama)**.
3. Click **Use a cloud model** or **Use this computer**.

A cloud model gives better results and is fast, but Sciribe sends your text to the provider. A model on this computer keeps your text on the computer, but needs a strong computer.

## Use a cloud model

1. In the AI setup, click **Use a cloud model**.
2. In **Provider**, choose OpenAI (ChatGPT), Anthropic (Claude), Google (Gemini) or xAI (Grok).
3. Click **Open billing**. Sign in at the provider and add credit or a payment method.
4. Click **Create a key**. Create an API key at the provider and copy it.
5. Paste the key in **Paste the key**. Click **Save and test**.
6. When Sciribe shows "Connected", choose a model and click **Next**.

A chat subscription, such as ChatGPT Plus, doesn't include the API. You pay the provider for each use. Sciribe keeps the key in your computer's keychain, never in a file.

## Use a model on this computer

Local AI needs 16 GB of memory and 10 GB of free disk space.

1. In the AI setup, click **Use this computer**. Sciribe checks the memory, graphics and disk.
2. If Ollama is not installed, follow the steps under **Install Ollama**. Click **Download Ollama**. Sciribe checks again every few seconds.
3. If Ollama is installed but not running, click **Start Ollama**.
4. In **Model**, choose a model. A model with **Recommended** works best on your computer. If the model is not on the computer, Sciribe downloads it.
5. Click **Next**.

When you quit, Sciribe stops the Ollama that it started.

## Change the model

- To change quickly, click the AI model button on the toolbar and choose a model. A ✓ marks the current model.
- To change the provider or other settings, choose **AI → Change model**. Settings → AI opens.

A local model that is not on the computer asks **Download**. Sciribe uses it when the download is done. You can see the progress in Settings → AI.

## Add, test or remove an API key

1. Open **Settings → AI**. Go to **API keys**.
2. To add a key, click **Get a key**, copy the key from the provider, paste it and click **Save**.
3. To check a key, click **Test**.
4. To remove a key, click **Remove**.

When you remove a key from Sciribe, the key still works at the provider. To stop it, revoke it at the provider.

## Test a model

1. Open **Settings → AI**.
2. Click **Test this model**.

The test takes about 30 seconds. It checks the speed, how well the model follows instructions and how well it handles citations. Sciribe shows the result and the date under the model.

## Set Thinking

Some models can think before they answer. This takes longer but can give better results.

1. Open **Settings → AI**.
2. In **Thinking**, choose **Auto**, **Off** or **On**.

With **Auto**, local models don't think. Cloud models think only for the writing tasks: Refine, Elaborate, Refine & cite and the literature review.

## See your AI usage

1. Choose **AI → Usage this month**.
2. Use the arrows to see other months.

The table shows requests and tokens for each provider, model and action, as the provider reports them. It shows no prices. For costs, click **Billing** to open the provider's billing page. A request that you cancel is not counted, but the provider can still charge for it.

## Get an OpenAlex key

**Find citations**, **Refine & cite** and the literature review search OpenAlex. They need a free OpenAlex key.

1. Open **Settings → Reference search**. Sciribe also opens it when you use Find citations without a key.
2. Click **Open OpenAlex**. Create a free account and open the API key page.
3. Copy your API key.
4. Paste it in Sciribe and click **Save**.

Sciribe shows how many searches you have each day and how many are left today. When you use all of today's searches, Find citations and Refine & cite stop until the searches come back.
