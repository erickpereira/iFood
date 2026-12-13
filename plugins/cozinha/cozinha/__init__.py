"""Núcleo de cálculo da consultora: despensa, receitas, CMV e preço.

Nada aqui depende de MCP nem de LLM. O servidor em ``server.py`` só expõe estas funções como
ferramentas; a regra de negócio e toda a aritmética ficam neste pacote, onde são testáveis.
"""
