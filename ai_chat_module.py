#!/usr/bin/env python3
"""
JARVIS AI - AI Chat Module
===========================
AI assistant chat functionality.

Features:
- Natural language query processing
- Weather information (placeholder)
- Joke telling
- Knowledge queries
- Extensible for AI API integration
"""

import random
import re
from typing import Optional, Dict, List
from datetime import datetime

from utils import Logger


class AIChatModule:
    """
    AI Chat Module for JARVIS AI.
    
    Provides conversational AI capabilities:
    - Question answering
    - Weather information
    - Jokes and fun facts
    - Extensible for external AI APIs
    """
    
    def __init__(self):
        """Initialize the AI Chat Module."""
        self.logger = Logger("AIChat")
        
        # Conversation history
        self.conversation_history: List[Dict] = []
        self.max_history = 10
        
        # Knowledge base
        self.knowledge_base = self._init_knowledge_base()
        
        # Jokes collection
        self.jokes = self._init_jokes()
        
        # Fun facts
        self.fun_facts = self._init_fun_facts()
        
        # External AI API (placeholder)
        self.external_ai = None
        
        self.logger.info("AI Chat Module initialized")
        
    def _init_knowledge_base(self) -> Dict:
        """Initialize knowledge base with common topics."""
        return {
            'python': """
                Python is a high-level, interpreted programming language known for its 
                readability and versatility. It was created by Guido van Rossum in 1991.
                Python is widely used in web development, data science, AI, automation, 
                and scientific computing.
            """,
            'kubernetes': """
                Kubernetes is an open-source container orchestration platform developed by Google.
                It automates the deployment, scaling, and management of containerized applications.
                Kubernetes groups containers into logical units called pods for easy management.
            """,
            'docker': """
                Docker is a platform for developing, shipping, and running applications in containers.
                Containers are lightweight, portable, and ensure consistency across environments.
                Docker revolutionized application deployment and microservices architecture.
            """,
            'artificial intelligence': """
                Artificial Intelligence (AI) is the simulation of human intelligence by machines.
                It includes machine learning, natural language processing, computer vision, and robotics.
                AI powers applications like virtual assistants, recommendation systems, and autonomous vehicles.
            """,
            'machine learning': """
                Machine Learning is a subset of AI that enables systems to learn from data.
                It includes supervised learning, unsupervised learning, and reinforcement learning.
                Common algorithms include neural networks, decision trees, and support vector machines.
            """,
            'neural network': """
                Neural networks are computing systems inspired by biological neural networks.
                They consist of interconnected nodes (neurons) organized in layers.
                Deep learning uses neural networks with many layers to solve complex problems.
            """,
            'blockchain': """
                Blockchain is a distributed ledger technology that records transactions across many computers.
                It ensures transparency, security, and immutability of data.
                Blockchain is the foundation of cryptocurrencies like Bitcoin and Ethereum.
            """,
            'cloud computing': """
                Cloud computing delivers computing services over the internet.
                It includes Infrastructure as a Service (IaaS), Platform as a Service (PaaS), 
                and Software as a Service (SaaS). Major providers include AWS, Azure, and Google Cloud.
            """,
            'linux': """
                Linux is a family of open-source Unix-like operating systems.
                It was created by Linus Torvalds in 1991. Linux powers servers, embedded systems, 
                and Android smartphones. Popular distributions include Ubuntu, Fedora, and CentOS.
            """,
            'git': """
                Git is a distributed version control system for tracking code changes.
                It was created by Linus Torvalds in 2005. Git enables collaboration, 
                branching, and merging in software development. GitHub is a popular Git hosting service.
            """
        }
        
    def _init_jokes(self) -> List[str]:
        """Initialize jokes collection."""
        return [
            "Why do programmers prefer dark mode? Because light attracts bugs!",
            "Why did the developer go broke? Because he used up all his cache!",
            "How many programmers does it take to change a light bulb? None, that's a hardware problem!",
            "Why do Java developers wear glasses? Because they don't C#!",
            "What's a computer's favorite snack? Microchips!",
            "Why was the function sad? It didn't get any calls!",
            "What do you call a computer that sings? A Dell!",
            "Why did the programmer quit his job? Because he didn't get arrays!",
            "What's the object-oriented way to become wealthy? Inheritance!",
            "Why do Python programmers prefer snakes? Because they don't have to worry about brackets!",
            "What did the router say to the doctor? It hurts when IP!",
            "Why was the computer cold? It left its Windows open!",
            "What do you call a bug that won't go away? A feature!",
            "Why did the database administrator leave his wife? She had too many one-to-many relationships!",
            "What's a programmer's favorite place? The Foo Bar!"
        ]
        
    def _init_fun_facts(self) -> List[str]:
        """Initialize fun facts collection."""
        return [
            "The first computer bug was an actual moth found in a Harvard Mark II computer in 1947.",
            "The term 'computer' originally referred to people who performed calculations.",
            "The first computer mouse was made of wood in 1964 by Doug Engelbart.",
            "The QWERTY keyboard layout was designed to slow down typing to prevent jamming.",
            "The first 1GB hard drive, announced in 1980, weighed over 500 pounds.",
            "There are over 700 programming languages in existence.",
            "The first computer virus was created in 1983 and was called the 'Elk Cloner'.",
            "JavaScript was created in just 10 days by Brendan Eich in 1995.",
            "The Python programming language is named after Monty Python, not the snake.",
            "The first domain ever registered was symbolics.com in 1985.",
            "About 90% of the world's currency exists only on computers.",
            "The average computer user blinks 7 times a minute, less than half the normal rate.",
            "Email was invented before the World Wide Web.",
            "The first Apple computer was priced at $666.66.",
            "More than 90% of the world's data was created in the last two years."
        ]
        
    def ask(self, query: str) -> str:
        """
        Process a user query and return a response.
        
        Args:
            query: User's question or statement
            
        Returns:
            AI response
        """
        query = query.lower().strip()
        
        self.logger.info(f"Query: {query}")
        
        # Add to conversation history
        self._add_to_history('user', query)
        
        # Process query
        response = self._process_query(query)
        
        # Add response to history
        self._add_to_history('assistant', response)
        
        return response
        
    def _process_query(self, query: str) -> str:
        """
        Process and respond to a query.
        
        Args:
            query: User query
            
        Returns:
            Response string
        """
        # Greetings
        if any(word in query for word in ['hello', 'hi', 'hey', 'greetings']):
            return random.choice([
                "Hello, Sir! How may I assist you today?",
                "Greetings! JARVIS at your service.",
                "Hello! Ready to assist you.",
                "Good day! What can I do for you?"
            ])
            
        # Farewell
        if any(word in query for word in ['bye', 'goodbye', 'see you', 'exit']):
            return random.choice([
                "Goodbye, Sir! Have a great day.",
                "Until next time, Sir.",
                "Shutting down conversation mode. Goodbye!"
            ])
            
        # Thanks
        if any(word in query for word in ['thank', 'thanks']):
            return random.choice([
                "You're welcome, Sir!",
                "At your service, always.",
                "My pleasure, Sir!"
            ])
            
        # Identity
        if any(word in query for word in ['who are you', 'your name', 'what are you']):
            return "I am JARVIS, your AI assistant. I can help you with voice commands, gesture control, and answering questions."
            
        # Time
        if 'time' in query:
            current_time = datetime.now().strftime("%I:%M %p")
            return f"The current time is {current_time}."
            
        # Date
        if 'date' in query:
            current_date = datetime.now().strftime("%A, %B %d, %Y")
            return f"Today is {current_date}."
            
        # Joke
        if 'joke' in query or 'funny' in query:
            return self.tell_joke()
            
        # Fun fact
        if 'fact' in query:
            return self.tell_fun_fact()
            
        # Weather (placeholder)
        if 'weather' in query:
            return self.get_weather()
            
        # Help
        if 'help' in query:
            return """
                I can help you with:
                - Answering questions about technology
                - Telling jokes and fun facts
                - Providing the time and date
                - Weather information (when configured)
                Just ask me anything!
            """
            
        # Knowledge base queries
        for topic, info in self.knowledge_base.items():
            if topic in query:
                return info.strip()
                
        # Capabilities
        if any(word in query for word in ['can you do', 'capabilities', 'features']):
            return """
                I can:
                - Control your computer with voice commands
                - Track hand gestures for cursor control
                - Open applications and websites
                - Control volume and media playback
                - Take screenshots
                - Answer questions and tell jokes
                - And much more!
            """
            
        # Default response
        return random.choice([
            "I'm not sure I understand. Could you rephrase that?",
            "I don't have information about that yet. Try asking about technology topics.",
            "Interesting question! I'm still learning about that topic.",
            "I can help you with voice commands, gestures, and general questions. What would you like to know?"
        ])
        
    def tell_joke(self) -> str:
        """
        Tell a random joke.
        
        Returns:
            Joke string
        """
        return random.choice(self.jokes)
        
    def tell_fun_fact(self) -> str:
        """
        Tell a random fun fact.
        
        Returns:
            Fun fact string
        """
        return random.choice(self.fun_facts)
        
    def get_weather(self, location: Optional[str] = None) -> str:
        """
        Get weather information (placeholder).
        
        Args:
            location: Optional location for weather
            
        Returns:
            Weather information string
        """
        # This is a placeholder - in a real implementation,
        # you would integrate with a weather API like OpenWeatherMap
        
        return "Weather information requires API integration. Please configure a weather API key to use this feature."
        
    def search_knowledge(self, topic: str) -> str:
        """
        Search knowledge base for a topic.
        
        Args:
            topic: Topic to search for
            
        Returns:
            Information about the topic
        """
        topic = topic.lower()
        
        for key, info in self.knowledge_base.items():
            if topic in key or key in topic:
                return info.strip()
                
        return f"I don't have information about '{topic}' in my knowledge base."
        
    def add_knowledge(self, topic: str, information: str):
        """
        Add new knowledge to the base.
        
        Args:
            topic: Topic name
            information: Topic information
        """
        self.knowledge_base[topic.lower()] = information
        self.logger.info(f"Added knowledge: {topic}")
        
    def _add_to_history(self, role: str, content: str):
        """
        Add entry to conversation history.
        
        Args:
            role: 'user' or 'assistant'
            content: Message content
        """
        self.conversation_history.append({
            'role': role,
            'content': content,
            'timestamp': datetime.now().isoformat()
        })
        
        # Trim history if too long
        if len(self.conversation_history) > self.max_history:
            self.conversation_history.pop(0)
            
    def get_conversation_history(self) -> List[Dict]:
        """
        Get conversation history.
        
        Returns:
            List of conversation entries
        """
        return self.conversation_history.copy()
        
    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history.clear()
        self.logger.info("Conversation history cleared")
        
    def set_external_ai(self, api_key: str, provider: str = 'openai'):
        """
        Set up external AI API integration.
        
        Args:
            api_key: API key for the service
            provider: AI provider name ('openai', 'google', etc.)
        """
        # Placeholder for external AI integration
        self.logger.info(f"External AI integration with {provider} configured")
        # Implementation would initialize the appropriate API client


# Test the module if run directly
if __name__ == "__main__":
    print("Testing AI Chat Module...")
    print("=" * 50)
    
    ai = AIChatModule()
    
    print("\nAsk me anything! Type 'exit' to quit.\n")
    
    while True:
        try:
            query = input("You: ").strip()
            
            if query.lower() in ['exit', 'quit', 'bye']:
                print("AI: Goodbye!")
                break
                
            if query:
                response = ai.ask(query)
                print(f"AI: {response}\n")
                
        except KeyboardInterrupt:
            print("\nAI: Goodbye!")
            break
        except Exception as e:
            print(f"Error: {e}")
